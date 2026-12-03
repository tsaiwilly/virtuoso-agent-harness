"""More tool regression tests: transient, noise, Monte Carlo, two-stage, folded cascode, LDO,
bandgap, ring VCO and clock buffer. Synthetic data only: no PDK content.

Covers: step regime, clock metrics, VCO figure of merit, table gain at the
device's own drain voltage, miller / fc / ldo sizing from tables, PLL noise budget, Monte Carlo / noise / phase-noise
readers, one-line Monte Carlo block, several netlists per run, design variables replaced by a model file, and a
swept variable that shares its name with a saved net.
"""
import csv
import math
import os
import sys
import unittest

import test_usage_regressions as lab
from test_usage_regressions import ANA, SIM, read, run, tmpdir, write

sys.path.insert(0, SIM)
import netlist_tool as nt  # noqa: E402
import results_to_csv as rtc  # noqa: E402
import run_spectre as rs  # noqa: E402
import vb_helpers as vb  # noqa: E402


def wave(rows, header=("time", "v")):
    path = os.path.join(tmpdir(), "w.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([header, *rows])
    return path


class TestStepAndClock(unittest.TestCase):
    def expo(self, tau, step=0.02, t0=1e-8, n=4000, t_end=1e-7):
        return [[k * t_end / n, 0.5 + (step * (1 - math.exp(-(k * t_end / n - t0) / tau)) if k * t_end / n > t0 else 0.0)]
                for k in range(n + 1)]

    def test_pulse_needs_one_edge_at_a_time(self):
        rows = [[k * 1e-10, 0.6 if 100 <= k < 500 else 0.5] for k in range(1000)]
        code, out = run("analog_calc.py", "step", wave(rows), "--t-step", "9n", folder=ANA)
        self.assertNotEqual(code, 0)
        self.assertIn("--t-end", out)
        code, out = run("analog_calc.py", "step", wave(rows), "--t-step", "9n", "--t-end", "45n", folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("step +0.1 V", out)

    def test_linear_settling_is_not_called_slew(self):
        gbw = 100e6
        tau = 1 / (2 * math.pi * gbw)
        code, out = run("analog_calc.py", "step", wave(self.expo(tau)), "--t-step", "10n", "--gbw", "100M", folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("linear settling", out)
        self.assertIn("NOT the slew rate", out)
        self.assertNotIn("slew rate (20-80%)", out)

    def test_slew_limited_ramp_with_gbw(self):
        rows = [[k * 1e-10, 0.5 + min(0.2, max(0.0, (k * 1e-10 - 1e-8) * 20e6))] for k in range(1000)]   # 20 V/us ramp
        code, out = run("analog_calc.py", "step", wave(rows), "--t-step", "10n", "--gbw", "100M", folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("slew-limited", out)
        self.assertRegex(out, r"maximum slope\s+20(\.0\d*)? V/us")

    def test_two_pole_step_without_gbw_is_not_decided(self):
        rows = [[k * 1e-10, 0.5 + min(0.02, max(0.0, (k * 1e-10 - 1e-8) * 4e6))] for k in range(1000)]
        code, out = run("analog_calc.py", "step", wave(rows), "--t-step", "10n", folder=ANA)
        self.assertIn("not decided from one record", out)

    def test_clock_metrics(self):
        f0, duty = 5e9, 0.52
        rows = []
        for k in range(4000):
            t = k * 0.25e-12
            ph = (t * f0) % 1.0
            edge = 0.04                                                    # linear edges, 4 % of the period each
            v = ph / edge if ph < edge else 1.0 if ph < duty else max(0.0, 1 - (ph - duty) / edge) if ph < duty + edge else 0.0
            rows.append([t, 1.0 * v])
        code, out = run("analog_calc.py", "clock", wave(rows), "--t-start", "100p", "--vdd", "1.0", folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"frequency\s+5(\.0+)? GHz")
        self.assertRegex(out, r"duty cycle\s+52\.0\d %")
        self.assertIn("100 % of 1 V", out)

    def test_clock_that_does_not_run(self):
        code, out = run("analog_calc.py", "clock", wave([[k * 1e-12, 0.45 + 1e-6 * k] for k in range(200)]), folder=ANA)
        self.assertNotEqual(code, 0)
        self.assertIn("not a running clock", out)

    def test_vco_fom(self):
        code, out = run("analog_calc.py", "fom", "vco", "--pn", "-100", "--f0", "10G", "--offset", "1M", "--p", "10m", folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("-170.0 dBc/Hz", out)                                # -100 - 80 + 10


class TestSizingFromTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.lut, _ = lab.TestGmidLut().build()

    def test_gain_follows_the_drain_voltage(self):
        import analog_calc as ac
        rec = ac.lut_query(ac.load_lut(self.lut), 0.2, 15)
        hi = rec["gm_gds"]
        self.assertAlmostEqual(ac.gain_at(rec, 0.5)[0], hi, delta=1e-6 * hi)
        self.assertAlmostEqual(ac.gain_at(rec, 0.15)[0], hi * 0.15 / 0.5, delta=1e-3 * hi)   # synthetic gds ~ 1/|VDS|
        self.assertAlmostEqual(ac.gain_at(rec, 0.25)[0], hi * 0.25 / 0.5, delta=0.03 * hi)
        gain, note = ac.gain_at(rec, 0.05)
        self.assertAlmostEqual(gain, hi * 0.1 / 0.5, delta=1e-3 * hi)
        self.assertIn("lower in reality", note)

    def test_lookup_by_vgs(self):
        code, out = run("analog_calc.py", "lut", "--table", self.lut, "--l", "0.2", "--vgs", "0.5", "--id", "10u", folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("|VGS| = 0.5 V at L = 0.2 -> gm/ID =", out)
        self.assertIn("for ID = 10 uA", out)

    def miller(self, *more):
        t = f"{self.lut}:0.2"
        return run("analog_calc.py", "miller", "--gbw", "20M", "--cl", "2p", "--vdd", "1.0", "--gmid-in", "20", "--gmid-load", "14",
                   "--gmid-2nd", "14", "--gmid-2nd-load", "18", "--gmid-tail", "18", "--lut-in", t, "--lut-load", t,
                   "--lut-2nd", t, "--lut-tail", t, *more, folder=ANA)

    def test_miller_from_tables(self):
        code, out = self.miller("--vcm", "0.6")
        self.assertEqual(code, 0, out)
        for text in ("Balance: M6 =", "Mirror: M7 =", "A0 at the devices' own |VDS|", "unity-gain frequency with p2",
                     "p2 with Cgg6", "input CM range"):
            self.assertIn(text, out)
        code, out = self.miller("--vcm", "0.3", "--input-type", "p", "--vout", "0.5")
        self.assertIn("with the output at 0.5 V", out)
        lo, hi = map(float, out.split("input CM range (all saturated)")[1].split("V")[0].split(".."))
        self.assertLess(lo, hi)
        self.assertLess(hi, 1.0)                                           # real voltages, not mirrored about VDD

    def test_miller_warns_when_unbalanced(self):
        t = f"{self.lut}:0.2"
        code, out = run("analog_calc.py", "miller", "--gbw", "20M", "--cl", "2p", "--vdd", "1.0", "--vcm", "0.6", "--lut-in", t,
                        "--lut-load", t, "--lut-2nd", f"{self.lut}:0.1", "--lut-tail", t, folder=ANA)
        self.assertIn("UNBALANCED", out)

    def test_folded_cascode_and_ldo(self):
        ls = ["--l-in", "0.2", "--l-tail", "0.2", "--l-src", "0.2", "--l-cas", "0.1", "--l-mcas", "0.1", "--l-mir", "0.2"]
        code, out = run("analog_calc.py", "fc", "--gbw", "50M", "--cl", "2p", "--lut-n", self.lut, "--lut-p", self.lut, "--vdd", "1.2",
                        "--vcm", "0.6", "--gmid-src", "6", "--gmid-mir", "6", *ls, folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("Do not simulate this sizing", out)                  # strong-inversion sources leave no range at 1.2 V
        code, out = run("analog_calc.py", "fc", "--gbw", "50M", "--cl", "2p", "--lut-n", self.lut, "--lut-p", self.lut, "--vdd", "3.3",
                        "--vcm", "1.6", "--gmid-src", "16", "--gmid-mir", "16", "--gmid-cas", "20", "--gmid-mcas", "20", *ls,
                        folder=ANA)
        self.assertEqual(code, 0, out)
        for text in ("folding cascode gate", "A0 at the devices' own |VDS|", "gain is limited by", "folding pole fp2"):
            self.assertIn(text, out)
        self.assertNotIn("SHORT", out)
        code, out = run("analog_calc.py", "ldo", "--vin", "1.0", "--vin-min", "0.9", "--vout", "0.7", "--il-max", "2m", "--il-min",
                        "20u", "--cout", "100n", "--esr", "0.2", "--lut-pass", f"{self.lut}:0.1", "--gmid-pass", "16",
                        "--a-ea-db", "34", "--gm-ea", "700u", folder=ANA)
        self.assertEqual(code, 0, out)
        for text in ("gate range the EA must drive", "load regulation, whole range", "IL,max", "IL,min", "ESR zero"):
            self.assertIn(text, out)

    def test_pll_noise_budget(self):
        pn = wave([[f, -70 - 20 * math.log10(f / 1e6)] for f in (1e4, 1e5, 1e6, 1e7, 1e8, 1e9)], ("freq", "l_dbc"))
        args = ["pll", "--design", "--pm", "60", "--kvco", "1G", "--icp", "200u", "--n", "64", "--fref", "156.25M", "--vco-pn", pn,
                "--inband", "-120", "--f1", "10k", "--f2", "1G"]
        code, narrow = run("serdes_calc.py", *args, "--fc", "500k", folder=ANA)
        self.assertEqual(code, 0, narrow)
        code, wide = run("serdes_calc.py", *args, "--fc", "5M", folder=ANA)
        grab = lambda text, key: float(text.split(key)[1].split("fs")[0])   # noqa: E731
        self.assertGreater(grab(narrow, "VCO (high-pass)"), 3 * grab(wide, "VCO (high-pass)"))      # a wider loop removes VCO noise
        self.assertLess(grab(narrow, "in-band floor (low-pass)"), grab(wide, "in-band floor (low-pass)"))
        self.assertIn("Largest part: VCO", narrow)


class TestNetlistAndRun(unittest.TestCase):
    def test_one_line_block_becomes_a_block(self):
        text = nt.expand_block("mc1 montecarlo numruns=20 seed=1 { dcOp dc ; ac1 ac start=1 stop=1G }")
        self.assertEqual(text.splitlines(), ["mc1 montecarlo numruns=20 seed=1 {", "    dcOp dc", "    ac1 ac start=1 stop=1G", "}"])
        self.assertEqual(nt.expand_block("tran tran stop=1u"), "tran tran stop=1u")
        code, out = run("netlist_tool.py", "snippet", "tran")
        self.assertEqual(code, 0, out)
        self.assertIn("tran tran stop=", out)

    INFO = ('HEADER\n"PSFversion" "1.00"\nTYPE\n"top-level" STRUCT(\n"VDD" FLOAT DOUBLE\n"R1" FLOAT DOUBLE\n"CL" FLOAT DOUBLE\n'
            ') PROP(\n"key" "parameters"\n)\nVALUE\n"top-level" "top-level" (\n1.000000e+00\n{r1}\n2.000000e-12\n)\nEND\n')

    def test_model_file_replacing_a_design_variable(self):
        d = tmpdir()
        net = write(os.path.join(d, "tb.scs"), 'parameters VDD=1.0 R1=5.38k CL=2p \\\n    VX=VDD/2\nsubckt a b\nparameters R1=1\nends a\n')
        raw = os.path.join(d, "tb.raw")
        write(os.path.join(raw, "designParamVals.info"), self.INFO.format(r1="0.000000e+00"))
        from pathlib import Path
        self.assertEqual(rs.requested_parameters(read(net)), {"VDD": 1.0, "R1": 5380.0, "CL": 2e-12})
        bad = rs.overridden_parameters(Path(net), Path(raw))
        self.assertEqual(len(bad), 1)
        self.assertIn("R1: netlist 5380, simulator used 0", bad[0])
        write(os.path.join(raw, "designParamVals.info"), self.INFO.format(r1="5.380000e+03"))
        self.assertEqual(rs.overridden_parameters(Path(net), Path(raw)), [])
        self.assertEqual(rs.overridden_parameters(Path(net), Path(d)), [])           # no info file: nothing to compare

    def test_several_netlists_in_one_option(self):
        text = read(os.path.join(SIM, "run_spectre.py"))
        self.assertIn('"--netlist", action="extend", nargs="+"', text)

    def test_sweep_variable_named_like_a_net(self):
        rows = "".join(f'"VIN" {0.6 + 0.1 * k:.3f}\n"V_IN:p" {-1e-3 * k:.6e}\n"VIN" {0.6 + 0.1 * k:.3f}\n"VOUT" {0.5 + 0.01 * k:.3f}\n'
                       for k in range(4))
        path = write(os.path.join(tmpdir(), "lineSweep.dc"),
                     'HEADER\nTYPE\nSWEEP\n"VIN" "sweep" PROP(\n"grid" 1\n)\nTRACE\n"V_IN:p" "I"\n"VIN" "V"\n"VOUT" "V"\nVALUE\n' + rows + "END\n")
        data = vb.read_psf_sweep_collision(path)
        self.assertEqual(list(data), ["sweep:VIN", "V_IN:p", "VIN", "VOUT"])
        self.assertEqual(data["VOUT"], [0.5, 0.51, 0.52, 0.53])
        self.assertEqual(data["sweep:VIN"], data["VIN"])
        header, out = vb.series_csv_rows(data, "VOUT", "lineSweep.dc")
        self.assertEqual(header, ["VIN", "v"])
        self.assertEqual(out[1], [0.7, 0.51])
        plain = write(os.path.join(tmpdir(), "t.dc"), 'HEADER\nTYPE\nSWEEP\n"temp" "sweep"\nTRACE\n"VOUT" "V"\nVALUE\n"temp" 1\n"VOUT" 2\nEND\n')
        self.assertIsNone(vb.read_psf_sweep_collision(plain))

    def test_noise_csv_header(self):
        header, _ = vb.series_csv_rows({"freq": [1.0, 10.0], "out": [2e-9, 1e-9]}, "out", "noiseOut.noise")
        self.assertEqual(header, ["freq", "vn"])


class TestResultReaders(unittest.TestCase):
    def mc_dir(self, values, spectre_out=True):
        d = tmpdir()
        raw = os.path.join(d, "tb_mc.raw")
        point = 'HEADER\nTYPE\nVALUE\n"VOUT" "V" {v:.9e}\n"VIN" "V" 6.000000000e-01\nEND\n'
        write(os.path.join(raw, "dcOp.dc"), point.format(v=0.6))
        for k, v in enumerate(values, 1):
            write(os.path.join(raw, f"mc1-{k:03d}_dcOp.dc"), point.format(v=0.6 + v))
        if spectre_out:
            write(os.path.join(d, "spectre.out"), f"Monte Carlo Analysis `mc1': iteration = (1 -> {len(values)})\n    seed = 4711\n")
        return d, raw

    def test_monte_carlo_statistics(self):
        values = [1e-3 * math.sin(1.7 * k) for k in range(200)]
        d, raw = self.mc_dir(values)
        out_csv = os.path.join(d, "r.csv")
        code, out = run("results_to_csv.py", "mc", raw, "--expr", "VOUT-VIN", "--metric", "Vos", "--condition", "tt_27", "--out", out_csv)
        self.assertEqual(code, 0, out)
        self.assertIn("200 iterations of 200 requested, seed 4711", out)
        rows = {r[0]: r[2] for r in list(csv.reader(read(out_csv).splitlines()))[1:]}
        mean = sum(values) / 200 * 1e3
        sigma = math.sqrt(sum((v * 1e3 - mean) ** 2 for v in values) / 199)
        self.assertAlmostEqual(float(rows["Vos_mean"]), mean, places=6)
        self.assertAlmostEqual(float(rows["Vos_sigma"]), sigma, places=6)
        self.assertAlmostEqual(float(rows["Vos_3s"]), abs(mean) + 3 * sigma, places=6)

    def test_monte_carlo_zero_and_second_state(self):
        d, raw = self.mc_dir([0.0] * 20)
        code, out = run("results_to_csv.py", "mc", raw, "--expr", "VOUT-VIN", "--metric", "Vos", "--condition", "tt_27",
                        "--out", os.path.join(d, "r.csv"))
        self.assertEqual(code, 1)
        self.assertIn("INVALID", out)
        values = [1e-3 * math.sin(1.7 * k) for k in range(180)] + [-0.5] * 20          # 20 samples did not start
        d, raw = self.mc_dir(values)
        code, out = run("results_to_csv.py", "mc", raw, "--expr", "VOUT-VIN", "--metric", "Vos", "--condition", "tt_27",
                        "--out", os.path.join(d, "r.csv"))
        self.assertEqual(code, 1)
        self.assertIn("20 of 200 samples", out)
        self.assertIn("another operating state", out)
        self.assertIn("(180 samples)", out)
        code, out = run("results_to_csv.py", "mc", raw, "--expr", "VOUT-NOPE", "--metric", "Vos", "--condition", "tt_27",
                        "--out", os.path.join(d, "r.csv"))
        self.assertNotEqual(code, 0)
        self.assertIn("not a saved signal", out)

    NOISE_HEAD = ('HEADER\nTYPE\n"V/sqrt(Hz)" FLOAT DOUBLE PROP(\n"units" "V/sqrt(Hz)"\n)\n"dev" STRUCT(\n"id" FLOAT DOUBLE PROP(\n'
                  '"units" "V^2/Hz"\n)\n"fn" FLOAT DOUBLE PROP(\n"units" "V^2/Hz"\n)\n"total" FLOAT DOUBLE PROP(\n"units" "V^2/Hz"\n)\n'
                  ') PROP(\n"key" "noise"\n)\nSWEEP\n"{x}" "sweep"\nTRACE\n"M1" "dev"\n"M2" "dev"\n"out" "V/sqrt(Hz)"\n{extra}VALUE\n')

    def noise_file(self, x="freq", name="n.noise", level=1e-8, gain=True):
        body = ""
        for f in (1e3, 1e4, 1e5, 1e6):
            o2 = level ** 2
            body += f'"{x}" {f:.6e}\n"M1" (\n{0.5 * o2:.6e}\n{0.25 * o2:.6e}\n{0.75 * o2:.6e}\n)\n"M2" (\n{0.25 * o2:.6e}\n0.0\n{0.25 * o2:.6e}\n)\n'
            body += f'"out" {level:.6e}\n' + ('"gain" 2.0\n' if gain else "")
        head = self.NOISE_HEAD.format(x=x, extra='"gain" "V/V"\n' if gain else "")
        return write(os.path.join(tmpdir(), name), head + body + "END\n")

    def test_noise_shares(self):
        code, out = run("results_to_csv.py", "noise", self.noise_file(), "--f1", "1k", "--f2", "1M", "--spot", "10k")
        self.assertEqual(code, 0, out)
        rms = 1e-8 * math.sqrt(1e6 - 1e3) * 1e6
        self.assertIn(f"output RMS            {rms:.4g} uV", out)
        self.assertIn(f"input-referred RMS    {rms / 2:.4g} uV", out)
        self.assertRegex(out, r"M1\s+75\.0 %\s+\(50\.0 / 25\.0\)")
        self.assertRegex(out, r"M2\s+25\.0 %")

    def test_phase_noise_in_dbc(self):
        pn = self.noise_file(x="relative frequency", name="pn1.pnoise", level=1e-6, gain=False)
        raw = os.path.dirname(pn)
        write(os.path.join(raw, "pss1.fd.pss"), 'HEADER\nTYPE\nSWEEP\n"freq" "sweep"\nTRACE\n"out" "V"\nVALUE\n"freq" 0.0\n"out" (0.45 0.0)\n'
              '"freq" 5.0e9\n"out" (0.3 -0.4)\n"freq" 1.0e10\n"out" (0.01 0.0)\nEND\n')
        dest = os.path.join(raw, "pn.csv")
        code, out = run("results_to_csv.py", "pnoise", raw, "--pss", "pss1", "--pnoise", "pn1", "--node", "out", "--spot", "10k",
                        "--csv-out", dest)
        self.assertEqual(code, 0, out)
        self.assertIn("amplitude 0.5 V peak", out)
        expected = 20 * math.log10(1e-6 * math.sqrt(2) / 0.5)
        self.assertIn(f"{expected:.1f} dBc/Hz", out)
        rows = list(csv.reader(read(dest).splitlines()))
        self.assertEqual(rows[0], ["freq", "l_dbc"])
        self.assertAlmostEqual(float(rows[1][1]), expected, places=6)
        code, out = run("results_to_csv.py", "pnoise", raw, "--pss", "pss1", "--pnoise", "pn1", "--node", "nope")
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
