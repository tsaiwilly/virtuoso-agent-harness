"""Analytical and synthetic regression tests for the offline tools and subcommands.

Covers:
  1. analog_calc.py: nodal (miller2, nmc, rnmc, tia), dcpath, vco (lc, ring), sar
  2. serdes_calc.py: s4p (.s2p and .s4p passivity, reciprocity, port-pair warning vs explicit mixed-mode Sdd21, CTLE cascade)
  3. spec_check.py: morris (plan + nonlinear interaction), yield (Clopper-Pearson, Cpk, bimodal outlier), pred (measured - predicted)
  4. netlist_anatomy.py: roles (High-Z & bulk hazard), constraints (symmetry & mismatch), equiv (flat vs hierarchical LVS)
  5. schematic_layout_check.py: audit (overlap, symmetry, body-piercing wire, 4-way dot junction) & route (obstacle-avoiding A*)
"""
from __future__ import annotations

import csv
import json
import math
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest

UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.normpath(os.path.join(HERE, "..", "..", "skills"))
ANALOG_CALC = os.path.join(SKILLS, "analog-design-methodology", "scripts", "analog_calc.py")
SERDES_CALC = os.path.join(SKILLS, "analog-design-methodology", "scripts", "serdes_calc.py")
SPEC_CHECK = os.path.join(SKILLS, "analog-design-methodology", "scripts", "spec_check.py")
NET_ANAT = os.path.join(SKILLS, "serdes-circuit-anatomy", "scripts", "netlist_anatomy.py")
SCH_CHECK = os.path.join(SKILLS, "virtuoso-design-sim", "scripts", "schematic_layout_check.py")


def run_py(script: str, *args: str):
    return subprocess.run([sys.executable, script, *args], capture_output=True, **UTF8)


class TestAnalogCalcUpgrades(unittest.TestCase):
    def test_nodal_miller2_and_rnmc(self):
        r = run_py(ANALOG_CALC, "nodal", "--mode", "miller2", "--gm1", "300u", "--g1", "3u", "--c1", "20f",
                   "--gm2", "1.5m", "--g2", "15u", "--c2", "30f", "--cc", "0.5p", "--rz", "667", "--cl", "2p")
        self.assertEqual(r.returncode, 0, r.stderr)
        # DC gain = (300/3)*(1500/15) = 10,000 = 80.00 dB
        self.assertIn("80.00 dB", r.stdout)
        self.assertIn("nodal PM", r.stdout)

        # RNMC violating gm3 < gm2*(1+CL/Cc1) must flag RHP RISK
        bad = run_py(ANALOG_CALC, "nodal", "--mode", "rnmc", "--gm1", "200u", "--g1", "2u",
                     "--gm2", "200u", "--g2", "2u", "--gm3", "5m", "--g3", "50u", "--cc", "1p", "--cc2", "0.3p", "--cl", "2p")
        self.assertEqual(bad.returncode, 0)
        self.assertIn("RHP RISK", bad.stdout)

    def test_nodal_tia_butterworth(self):
        r = run_py(ANALOG_CALC, "nodal", "--mode", "tia", "--cin", "1p", "--rf", "20k", "--gbw", "400e6", "--a0-db", "60", "--vn-oa", "3n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Butterworth Cf", r.stdout)
        self.assertIn("199.5 fF", r.stdout)
        self.assertIn("0.00 dB", r.stdout)
        self.assertIn("takeover freq", r.stdout)

    def test_dcpath_stack_interface_and_vgs_balance(self):
        ok = run_py(ANALOG_CALC, "dcpath", "--vdd", "1.0", "--vdd-min", "0.9",
                    "--stack", "P_load:0.10,N_in:0.10,N_tail:0.10", "--swing", "0.25", "--margin", "0.04",
                    "--n-floor", "0.22", "--p-ceil", "0.22", "--v-pin", "0.5", "--vgs-mirror", "0.42", "--vgs-stage2", "0.425")
        self.assertEqual(ok.returncode, 0)
        self.assertIn("-> OK", ok.stdout)
        self.assertIn("balanced", ok.stdout)

        crushed = run_py(ANALOG_CALC, "dcpath", "--vdd", "1.0", "--vdd-min", "0.85",
                         "--stack", "P1:0.18,P2:0.15,N1:0.15,N2:0.18", "--swing", "0.2",
                         "--n-floor", "0.30", "--p-ceil", "0.30", "--v-pin", "0.68",
                         "--vgs-mirror", "0.35", "--vgs-stage2", "0.52")
        self.assertIn("SHORT", crushed.stdout)
        self.assertIn("OUTSIDE WINDOW", crushed.stdout)
        self.assertIn("SYSTEMATIC OFFSET RISK", crushed.stdout)

    def test_vco_lc_and_ring_and_sar(self):
        lc = run_py(ANALOG_CALC, "vco", "--mode", "lc", "--topology", "cmos", "--l", "400p", "--f0", "10e9",
                    "--ql", "14", "--qc", "35", "--ibias", "2m", "--gmid", "12", "--vdd", "1.0", "--offset", "1e6",
                    "--bank-bits", "4", "--f-range", "0.25")
        self.assertEqual(lc.returncode, 0, lc.stderr)
        self.assertIn("tank Rp,diff", lc.stdout)
        self.assertIn("Leeson L(", lc.stdout)

        ring = run_py(ANALOG_CALC, "vco", "--mode", "ring", "--stages", "4", "--ibias", "250u", "--cl", "15f", "--vswing", "0.7", "--vdd", "1.0", "--offset", "1e6")
        self.assertEqual(ring.returncode, 0, ring.stderr)
        self.assertIn("oscillation frequency f0", ring.stdout)

        sar = run_py(ANALOG_CALC, "sar", "--bits", "10", "--fs", "50e6", "--vfs", "1.6", "--differential", "--thermo-bits", "3", "--kc-mismatch", "0.01")
        self.assertEqual(sar.returncode, 0, sar.stderr)
        self.assertIn("min C_total per side", sar.stdout)
        self.assertIn("dominant C_unit", sar.stdout)

    def test_rfc_fia_ringamp_ccia_and_lna(self):
        rfc = run_py(ANALOG_CALC, "rfc", "--gbw", "100e6", "--cl", "5p", "--k", "3", "--ft-mir", "6e9", "--iq-ab", "200u")
        self.assertEqual(rfc.returncode, 0, rfc.stderr)
        self.assertIn("3.00x vs equal-power FC", rfc.stdout)
        self.assertIn("Monticelli Class-AB", rfc.stdout)

        fia = run_py(ANALOG_CALC, "fia", "--mode", "fia", "--cres", "1p", "--cx", "250f", "--dvs", "0.2", "--gmid-eff", "42")
        self.assertEqual(fia.returncode, 0, fia.stderr)
        self.assertIn("33.60 V/V", fia.stdout)

        ring = run_py(ANALOG_CALC, "fia", "--mode", "ringamp", "--cl", "2p", "--iramp", "1.5m", "--td", "80p", "--a1", "12", "--a2", "10", "--vdz", "0.16")
        self.assertEqual(ring.returncode, 0, ring.stderr)
        self.assertIn("OSCILLATION RISK", ring.stdout)

        ccia = run_py(ANALOG_CALC, "ccia", "--cin", "10p", "--cfb", "100f", "--vn-gm1", "25n", "--bw", "10e3", "--fchop", "20e3", "--itot", "1.2u")
        self.assertEqual(ccia.returncode, 0, ccia.stderr)
        self.assertIn("NEF =", ccia.stdout)

        lna1 = run_py(ANALOG_CALC, "lna", "--mode", "ind-cs", "--f0", "2.4e9", "--gm", "25m", "--cgs", "180f", "--rg", "1.8")
        self.assertEqual(lna1.returncode, 0, lna1.stderr)
        self.assertIn("source inductor Ls", lna1.stdout)

        lna2 = run_py(ANALOG_CALC, "lna", "--mode", "nc-cg", "--f0", "5e9", "--z0", "50", "--rl", "200")
        self.assertEqual(lna2.returncode, 0, lna2.stderr)
        self.assertIn("A_CS = 1 + RL_CG/Z0 = 5.00 V/V", lna2.stdout)


class TestTouchstoneS4p(unittest.TestCase):
    def test_s4p_port_pairing_and_passivity(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "chan.s4p")
            # Ports 1/2 -> 3/4 ideal attenuated differential channel: S31 = S42 = 0.5 (-6.02 dB) at 10 GHz
            lines = [
                "# GHZ S MA R 50",
                "0.0  0 0 0 0 0.95 0 0 0   0 0 0 0 0 0 0.95 0   0.95 0 0 0 0 0 0 0   0 0 0.95 0 0 0 0 0",
                "10.0 0.1 0 0 0 0.5 -90 0.02 -90   0 0 0.1 0 0.02 -90 0.5 -90   0.5 -90 0.02 -90 0.1 0 0 0   0.02 -90 0.5 -90 0 0 0.1 0",
                "20.0 0.15 0 0 0 0.25 -180 0.02 -180   0 0 0.15 0 0.02 -180 0.25 -180   0.25 -180 0.02 -180 0.15 0 0 0   0.02 -180 0.25 -180 0 0 0.15 0",
            ]
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")

            # Without --pair: must warn and compare both conventions
            unpaired = run_py(SERDES_CALC, "s4p", p, "--baud", "20e9")
            self.assertEqual(unpaired.returncode, 0, unpaired.stderr)
            self.assertIn("WARNING: .s4p does NOT specify port pairing", unpaired.stdout)

            # With confirmed --pair 1,2,3,4 at 20 GBd (f_Nyq = 10 GHz): Sdd21 = 0.5 * (0.5 - 0.02 - 0.02 + 0.5) = 0.48 -> -6.38 dB
            paired = run_py(SERDES_CALC, "s4p", p, "--pair", "1,2,3,4", "--baud", "20e9",
                            "--ctle-gm", "10m", "--ctle-rs", "100", "--ctle-cs", "150f", "--ctle-rd", "150", "--ctle-cl", "50f")
            self.assertEqual(paired.returncode, 0, paired.stderr)
            self.assertIn("PASSIVE", paired.stdout)
            self.assertIn("-6.38 dB", paired.stdout)
            self.assertIn("channel*CTLE", paired.stdout)

    def test_frontier_serdes_mmse_tiadc_and_sspll(self):
        # partial-response target (alpha 0.7) with sequence detection vs full response on an invented heavy-ISI channel
        mm = run_py(SERDES_CALC, "mmse", "--cursors", "0.02,0.1,0.2,0.15,0.1,0.06,0.03,0.02,0.01",
                    "--ffe-taps", "15", "--ffe-pre", "4", "--dfe-taps", "1", "--snr-db", "24", "--pam", "4", "--alpha", "0.7")
        self.assertEqual(mm.returncode, 0, mm.stderr)
        self.assertIn("LESS noise enhancement than FR", mm.stdout)
        self.assertIn("+2.45 dB vs FR", mm.stdout)

        # 64x 6-bit TI-ADC budget at 100 GBd with round invented noise terms
        ti = run_py(SERDES_CALC, "tiadc", "--baud", "100e9", "--ways", "64", "--bits", "6",
                    "--vfs", "0.6", "--vn-rms", "1m", "--rj", "80f", "--skew", "50f")
        self.assertEqual(ti.returncode, 0, ti.stderr)
        self.assertIn("1.562 GHz", ti.stdout)
        self.assertIn("primary bottleneck           sampling clock RJ (57% share)", ti.stdout)

        # SSPLL vs divider PLL with round invented inputs
        ss = run_py(SERDES_CALC, "sspll", "--fout", "20e9", "--fref", "250e6", "--fc", "2e6",
                    "--vco-pn-1m", "-110", "--csam", "100f", "--vsw", "0.8", "--ref-pn", "-160",
                    "--buf-stages", "3", "--cdr-bw", "4e6", "--iq-err-deg", "0.5", "--power", "10m")
        self.assertEqual(ss.returncode, 0, ss.stderr)
        self.assertIn("+18.1 dB quieter in-band", ss.stdout)
        self.assertIn("-256.9 dB", ss.stdout)

    def test_frontier_clocking_vco_fracpll_ilcm_and_cdrpi(self):
        # Dual-core class-F VCO (3*f0 DM peak) plus a common-mode tank resonance at 2*f0 (--class-mode f23): the model
        # lowers the 1/f^3 corner by its assumed default divider of 8 (--cm-corner-div; 1 MHz -> 125 kHz)
        vco_f23 = run_py(ANALOG_CALC, "vco", "--mode", "lc", "--topology", "cmos", "--class-mode", "f23",
                         "--cores", "2", "--l", "250p", "--f0", "15e9", "--ql", "15", "--qc", "40",
                         "--ibias", "2.5m", "--gmid", "12", "--vdd", "1.0", "--f-corner", "1e6",
                         "--offset", "1e6", "--f-range", "0.25", "--area-mm2", "0.1")
        self.assertEqual(vco_f23.returncode, 0, vco_f23.stderr)
        self.assertIn("eff 1/f^3=125 kHz = --f-corner / 8, assumed", vco_f23.stdout)
        self.assertIn("class-F (3*f0 DM peak + 2*f0 CM resonance)", vco_f23.stdout)
        self.assertIn("-201.1 dBc/Hz", vco_f23.stdout)

        # DTC-based fractional-N PLL (double-sampling PD, DTC range split over 2 phases) vs a cascaded PLL with one shared DSM
        fp = run_py(SERDES_CALC, "fracpll", "--fout", "12.0005e9", "--fref", "250e6", "--fc", "2e6",
                    "--dsm-order", "2", "--dtc-bits", "10", "--dtc-phases", "2", "--dtc-inl-lsb", "0.2",
                    "--double-sample", "--vco-pn-1m", "-116", "--power", "10m")
        self.assertEqual(fp.returncode, 0, fp.stderr)
        self.assertIn("-64.5 dBc @ 500 kHz", fp.stdout)
        self.assertIn("-276.8 dB", fp.stdout)

        fp_casc = run_py(SERDES_CALC, "fracpll", "--fout", "12.0005e9", "--fref", "250e6", "--fc", "2e6",
                         "--cascaded", "--double-sample", "--vco-pn-1m", "-116")
        self.assertEqual(fp_casc.returncode, 0, fp_casc.stderr)
        self.assertIn("without DTC!", fp_casc.stdout)

        # Ring oscillator injection-locked from both edges + DLL false-lock check + feed-forward supply-jitter cancellation
        il = run_py(SERDES_CALC, "ilcm", "--fout", "9e9", "--fref", "125e6", "--beta", "0.8",
                    "--ftl-err-ppm", "20", "--comp-inj", "--vco-pn-1m", "-95", "--power", "4m",
                    "--dll-stages", "8", "--td-min", "10p", "--td-max", "22p",
                    "--spine-delay", "60p", "--vdd-ripple", "20m", "--psij-cancel-db", "12")
        self.assertEqual(il.returncode, 0, il.stderr)
        self.assertIn("spur = -66.0 dBc", il.stdout)
        self.assertIn("COVERS 1*T", il.stdout)
        self.assertIn("548 fs pp", il.stdout)

        # 25 GBd PAM4 CDR with a low-latency (2-UI) proportional path + jitter-attenuating retimer + 7-bit integrating PI
        cp = run_py(SERDES_CALC, "cdrpi", "--baud", "25e9", "--fclk", "6.25e9", "--kp", "0.00025", "--ki", "6e-7",
                    "--decim", "32", "--latency", "5", "--prop-latency-ui", "2", "--retimer-atten-db", "6",
                    "--pam", "4", "--pam4-filter", "symmetric+unambiguous", "--pi-mode", "integrating4", "--pi-bits", "7",
                    "--iq-err-deg", "0.4", "--ppm", "200")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("PM=88.7 deg, JTRAN peak=+0.14 dB", cp.stdout)
        self.assertIn("JTRAN -> -5.86 dB", cp.stdout)
        self.assertIn("0.92 LSBpp", cp.stdout)

    def test_op_table_psf_utf16_and_ctle_parasitics(self):
        op_script = str(Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "op_table.py")
        with tempfile.TemporaryDirectory() as td:
            raw_dir = Path(td) / "sim.raw"
            raw_dir.mkdir()
            psf_text = (
                'HEADER\n"PSFversion" "1.00"\nTYPE\n'
                '"bsim4" STRUCT(\n"ids" FLOAT DOUBLE PROP(\n"units" "A"\n)\n'
                '"vgs" FLOAT DOUBLE\n"vds" FLOAT DOUBLE\n"vdsat" FLOAT DOUBLE\n'
                '"gm" FLOAT DOUBLE\n"gds" FLOAT DOUBLE\n"region" FLOAT DOUBLE\n) PROP(\n"key" "inst"\n)\n'
                'VALUE\n"XDUT.M1" "bsim4" (\n1.0e-4 0.45 0.40 0.11 1.5e-3 2.0e-5 2.0\n) PROP(\n"model" "m"\n)\nEND\n'
            )
            (raw_dir / "dcOpInfo.info").write_text(psf_text, encoding="utf-8")
            r_psf = run_py(op_script, "--op", str(raw_dir))
            self.assertEqual(r_psf.returncode, 0, r_psf.stderr)
            self.assertIn("XDUT.M1", r_psf.stdout)
            self.assertIn("2 (saturation)", r_psf.stdout)

            # Windows PowerShell '>' writes UTF-16LE with BOM (0xff 0xfe)
            u16_path = Path(td) / "op_utf16.json"
            u16_path.write_bytes(b"\xff\xfe" + json.dumps({"M1": {"id": 5e-5, "vds": 0.4, "vdsat": 0.1, "region": 2}}).encode("utf-16-le"))
            r_u16 = run_py(op_script, "--op", str(u16_path))
            self.assertEqual(r_u16.returncode, 0, r_u16.stderr)

            # Branch currents in dcOp.dc can carry a trailing 'PROP(' on the VALUE line ("VLOAD:p" "I" -5.06e-06 PROP(...)
            res_csv_script = str(Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "results_to_csv.py")
            mc_raw = Path(td) / "mc_cp.raw"
            mc_raw.mkdir()
            (mc_raw / "dcOp.dc").write_text('HEADER\nVALUE\n"VLOAD:p" "I" -5.0e-06 PROP(\n"units" "A"\n)\nEND\n', encoding="utf-8")
            for k, val in [(1, -4.0e-6), (2, -6.0e-6), (3, -5.0e-6)]:
                (mc_raw / f"mc_cp-{k:03d}_dcOp.dc").write_text(
                    f'HEADER\nVALUE\n"VLOAD:p" "I" {val:.6e} PROP(\n"units" "A"\n)\nEND\n', encoding="utf-8"
                )
            out_mc = Path(td) / "mc_out.csv"
            r_mc = run_py(res_csv_script, "mc", str(mc_raw), "--expr", "VLOAD:p", "--metric", "Icp_err", "--unit", "uA", "--condition", "tt_27", "--out", str(out_mc))
            self.assertEqual(r_mc.returncode, 0, r_mc.stdout + r_mc.stderr)
            self.assertIn("Icp_err", out_mc.read_text(encoding="utf-8"))

        # Short-channel CTLE parasitic awareness (--gmgds, --cdd, --ctail)
        ct = run_py(SERDES_CALC, "ctle", "--gm", "10e-3", "--rs", "400", "--cs", "100e-15",
                    "--rd", "200", "--cl", "20e-15", "--fnyq", "12.5e9", "--gmid", "12",
                    "--gmgds", "8", "--cdd", "7e-15", "--ctail", "10e-15")
        self.assertEqual(ct.returncode, 0, ct.stderr)
        self.assertIn("-4.86 dB", ct.stdout)
        self.assertIn("boost vs DC 6.23 dB", ct.stdout)


class TestSpecCheckUpgrades(unittest.TestCase):
    def test_morris_plan_and_nonlinear_interaction_analysis(self):
        with tempfile.TemporaryDirectory() as td:
            plan_f = os.path.join(td, "plan.json")
            r1 = run_py(SPEC_CHECK, "morris", "--knobs", "X1:0:1,X2:0:1,X3:0:1", "--trajectories", "6", "--levels", "4", "--out-plan", plan_f)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            plan = json.loads(Path(plan_f).read_text(encoding="utf-8"))
            self.assertEqual(len(plan["runs"]), 6 * 4)

            # Synthetic function: Y = 10*X1 + 8*X2*X3 + 0.001*X3 -> X1 is purely linear (sigma ~ 0, high mu*), X2*X3 has high sigma!
            sum_f = os.path.join(td, "summary.csv")
            with open(sum_f, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["run_id", "metric", "value"])
                for pt in plan["runs"]:
                    v = pt["variables"]
                    y = 10.0 * v["X1"] + 8.0 * v["X2"] * v["X3"]
                    w.writerow([pt["run_id"], "Gain", f"{y:.8f}"])

            r2 = run_py(SPEC_CHECK, "morris", "--plan", plan_f, "--summary", sum_f)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("X1", r2.stdout)
            self.assertIn("nearly linear", r2.stdout)

    def test_yield_clopper_pearson_and_bimodal_outlier(self):
        # 0 failures in 30 runs -> upper failure bound = 1 - 0.05^(1/30) = 9.50 %
        r = run_py(SPEC_CHECK, "yield", "--n", "30", "--fails", "0", "--mean", "0.001", "--std", "0.001", "--max", "0.006")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("9.50%", r.stdout)
        self.assertIn("WARNING: 0/30", r.stdout)

        # std = 0 must fail as INVALID mismatch setup
        zero = run_py(SPEC_CHECK, "yield", "--n", "50", "--mean", "0.0", "--std", "0.0")
        self.assertNotEqual(zero.returncode, 0)
        self.assertIn("INVALID", zero.stdout)

        # Raw CSV with 2 dead-startup outliers far from main Gaussian cluster
        with tempfile.TemporaryDirectory() as td:
            mc_f = os.path.join(td, "mc.csv")
            with open(mc_f, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["Vos"])
                for i in range(98):
                    w.writerow([f"{0.0005 * ((i % 7) - 3):.6f}"])
                w.writerow(["0.85"])
                w.writerow(["0.88"])
            out = run_py(SPEC_CHECK, "yield", "--samples", mc_f, "--col", "Vos", "--max", "5.0")
            self.assertNotEqual(out.returncode, 0)
            self.assertIn("BIMODAL / SECOND-STATE WARNING", out.stdout)

    def test_pred_signed_error(self):
        with tempfile.TemporaryDirectory() as td:
            pf, mf = os.path.join(td, "p.json"), os.path.join(td, "m.json")
            Path(pf).write_text(json.dumps({"A0_dB": 55.0, "GBW": 100e6}), encoding="utf-8")
            Path(mf).write_text(json.dumps({"A0_dB": 46.0, "GBW": 95e6}), encoding="utf-8")
            r = run_py(SPEC_CHECK, "pred", "--pred", pf, "--meas", mf, "--strict")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("| A0_dB [] | 55 | 46 | -9 | FLAG (>gap) |", r.stdout)


class TestNetlistAnatomyUpgrades(unittest.TestCase):
    def test_roles_constraints_and_equiv(self):
        flat_scs = """simulator lang=spectre
subckt ota_flat VDD VSS VINP VINN VOUT VBIAS
  MP1 (NREF NREF VDD VDD) pmos_core l=100n w=4u nf=2
  MP2 (VOUT NREF VDD VDD) pmos_core l=100n w=4u nf=2
  MN1A (NREF VINP TAIL VSS) nmos_core l=100n w=2u nf=1
  MN1B (NREF VINP TAIL VSS) nmos_core l=100n w=2u nf=1
  MN2 (VOUT VINN TAIL TAIL) nmos_core l=100n w=4u nf=2
  MTAIL (TAIL VBIAS VSS VSS) nmos_core l=200n w=6u nf=2
  MDMY (VSS VSS VSS VSS) nmos_core l=100n w=1u nf=1
ends ota_flat

subckt mirror_child VDD D1 D2
  MP_A (D1 D1 VDD VDD) pmos_core l=100n w=4u nf=2
  MP_B (D2 D1 VDD VDD) pmos_core l=100n w=4u nf=2
ends mirror_child

subckt ota_hier VDD VSS VINP VINN VOUT VBIAS
  XMIR (VDD XREF VOUT) mirror_child
  M_INP (XREF VINP XTAIL VSS) nmos_core l=100n w=4u nf=2
  M_INN (VOUT VINN XTAIL VSS) nmos_core l=100n w=4u nf=2
  M_T (XTAIL VBIAS VSS VSS) nmos_core l=200n w=6u nf=2
ends ota_hier

subckt ota_clean_flat VDD VSS VINP VINN VOUT VBIAS
  MP1 (NREF NREF VDD VDD) pmos_core l=100n w=4u nf=2
  MP2 (VOUT NREF VDD VDD) pmos_core l=100n w=4u nf=2
  MN1A (NREF VINP TAIL VSS) nmos_core l=100n w=2u nf=1
  MN1B (NREF VINP TAIL VSS) nmos_core l=100n w=2u nf=1
  MN2 (VOUT VINN TAIL VSS) nmos_core l=100n w=4u nf=2
  MTAIL (TAIL VBIAS VSS VSS) nmos_core l=200n w=6u nf=2
  MDMY (VSS VSS VSS VSS) nmos_core l=100n w=1u nf=1
ends ota_clean_flat
"""
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "ckt.scs")
            Path(f).write_text(flat_scs, encoding="utf-8")

            roles = run_py(NET_ANAT, "roles", f, "ota_flat")
            self.assertEqual(roles.returncode, 0, roles.stderr)
            self.assertIn("PRIMARY INPUT STAGE", roles.stdout)
            # MN2 has bulk=TAIL (non-ground NMOS bulk!) -> must trigger WELL CHECK!
            self.assertIn("WELL CHECK", roles.stdout)

            cons = run_py(NET_ANAT, "constraints", f, "ota_flat")
            self.assertEqual(cons.returncode, 0, cons.stderr)
            self.assertIn("Symmetric pairs", cons.stdout)
            self.assertIn("asymmetric bulk tie", cons.stdout)

            # ota_clean_flat (split parallel MN1A+MN1B + dummy) vs ota_hier (hierarchical mirror_child, renamed internal nets): MUST BE EQUIVALENT!
            eq_ok = run_py(NET_ANAT, "equiv", f, "ota_clean_flat", f, "ota_hier")
            self.assertEqual(eq_ok.returncode, 0, eq_ok.stdout + eq_ok.stderr)
            self.assertIn("Verdict: EQUIVALENT", eq_ok.stdout)

            # ota_flat (MN2 bulk on TAIL) vs ota_hier (M_INN bulk on VSS): MUST FAIL EQUIVALENCE!
            eq_bad = run_py(NET_ANAT, "equiv", f, "ota_flat", f, "ota_hier")
            self.assertNotEqual(eq_bad.returncode, 0)
            self.assertIn("Verdict: MISMATCH", eq_bad.stdout)


class TestSchematicLayoutCheck(unittest.TestCase):
    def test_audit_catches_4way_pierce_and_asymmetry_and_accepts_clean(self):
        with tempfile.TemporaryDirectory() as td:
            clean = {
                "instances": [
                    {"name": "M1", "cell": "nmos", "xy": [1.0, 1.0], "orient": "R0", "bBox": [[0.75, 0.75], [1.25, 1.25]]},
                    {"name": "M2", "cell": "nmos", "xy": [3.0, 1.0], "orient": "MY", "bBox": [[2.75, 0.75], [3.25, 1.25]]},
                    {"name": "M3", "cell": "pmos", "xy": [1.0, 3.0], "orient": "MY", "bBox": [[0.75, 2.75], [1.25, 3.25]]},
                    {"name": "M4", "cell": "pmos", "xy": [3.0, 3.0], "orient": "R0", "bBox": [[2.75, 2.75], [3.25, 3.25]]},
                ],
                "pins": [
                    {"name": "VINP", "direction": "input", "xy": [0.25, 1.0]},
                    {"name": "VOUT", "direction": "output", "xy": [3.75, 2.0]},
                ],
                "wires": [
                    {"net": "D1", "points": [[1.0, 1.25], [1.0, 2.75]]},
                    {"net": "VOUT", "points": [[3.0, 1.25], [3.0, 2.75]]},
                    {"net": "VOUT", "points": [[3.0, 2.0], [3.75, 2.0]]},  # clean 3-way T-junction!
                ],
            }
            cf = os.path.join(td, "clean.json")
            Path(cf).write_text(json.dumps(clean), encoding="utf-8")
            r_ok = run_py(SCH_CHECK, "audit", cf, "--pairs", "M1:M2,M3:M4", "--strict")
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)
            self.assertIn("CLEAN", r_ok.stdout)

            # Dirty: wire pierces M1 body + 4-way self-junction at (2.0, 2.0) + asymmetric Y on M2
            dirty = json.loads(json.dumps(clean))
            dirty["instances"][1]["xy"] = [3.0, 1.25]
            dirty["wires"].append({"net": "BAD_PIERCE", "points": [[0.25, 1.0], [1.75, 1.0]]})
            dirty["wires"].append({"net": "TAIL", "points": [[1.5, 2.0], [2.5, 2.0]]})
            dirty["wires"].append({"net": "TAIL", "points": [[2.0, 1.5], [2.0, 2.5]]})
            df = os.path.join(td, "dirty.json")
            Path(df).write_text(json.dumps(dirty), encoding="utf-8")
            r_bad = run_py(SCH_CHECK, "audit", df, "--pairs", "M1:M2")
            self.assertNotEqual(r_bad.returncode, 0)
            self.assertIn("Asymmetric Y", r_bad.stdout)
            self.assertIn("pierces through instance body M1", r_bad.stdout)
            self.assertIn("Forbidden 4-way", r_bad.stdout)

    def test_obstacle_avoiding_orthogonal_router(self):
        with tempfile.TemporaryDirectory() as td:
            req = {
                "grid": 0.25,
                "buffer": 0.25,
                "obstacles": [{"name": "M_BLOCK", "bbox": [1.0, -0.5, 2.0, 0.5]}],
                "nets": [
                    {"name": "SIG_A", "from": [0.0, 0.0], "to": [3.0, 0.0]},
                    {"name": "SIG_B", "from": [0.0, 0.25], "to": [3.0, 0.25]},
                ],
            }
            rf = os.path.join(td, "req.json")
            of = os.path.join(td, "out.json")
            Path(rf).write_text(json.dumps(req), encoding="utf-8")
            r = run_py(SCH_CHECK, "route", rf, "--out", of)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            routed = json.loads(Path(of).read_text(encoding="utf-8"))
            self.assertEqual(len(routed["routes"]), 2)
            # Audit the generated routes against the obstacle: must have 0 errors!
            audit_in = {
                "instances": [{"name": "M_BLOCK", "xy": [1.5, 0.0], "bBox": [[1.0, -0.5], [2.0, 0.5]]}],
                "wires": routed["routes"],
            }
            af = os.path.join(td, "routed_audit.json")
            Path(af).write_text(json.dumps(audit_in), encoding="utf-8")
            ra = run_py(SCH_CHECK, "audit", af, "--grid", "0.25")
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)

    def test_check_annotations_catches_bulk_facing_halo_and_short_bulk_label(self):
        with tempfile.TemporaryDirectory() as td:
            # 1. Bulk-facing R0 (x=5.50) + MY (x=7.50) at dx=2.00 + short bulk label "VDD" inside halo
            cramped = {
                "instances": [
                    {"name": "MP_LEFT", "cell": "pmos", "xy": [5.50, 3.50], "orient": "R0", "bBox": [[5.50, 3.3125], [5.75, 3.6875]]},
                    {"name": "MP_RIGHT", "cell": "pmos", "xy": [7.50, 3.50], "orient": "MY", "bBox": [[7.25, 3.3125], [7.50, 3.6875]]},
                ],
                "labels": [
                    {"text": "VDD", "xy": [5.875, 3.50]},
                ],
                "wires": [],
            }
            f_bad = os.path.join(td, "cramped.json")
            Path(f_bad).write_text(json.dumps(cramped), encoding="utf-8")
            r_bad = run_py(SCH_CHECK, "audit", f_bad, "--check-annotations", "--strict")
            self.assertNotEqual(r_bad.returncode, 0)
            self.assertIn("cdsParam() annotation halo overlap between MP_LEFT and MP_RIGHT", r_bad.stdout)
            self.assertIn("Label 'VDD' overlaps cdsParam() annotation halo of MP_LEFT", r_bad.stdout)

            # 2. Widened bulk-facing dx=3.25 (x=6.00 & x=9.25) with direct rail tie (no label inside halo) -> CLEAN
            spacious = {
                "instances": [
                    {"name": "MP_LEFT", "cell": "pmos", "xy": [6.00, 3.50], "orient": "R0", "bBox": [[6.00, 3.3125], [6.25, 3.6875]]},
                    {"name": "MP_RIGHT", "cell": "pmos", "xy": [9.25, 3.50], "orient": "MY", "bBox": [[9.00, 3.3125], [9.25, 3.6875]]},
                ],
                "labels": [],
                "wires": [],
            }
            f_ok = os.path.join(td, "spacious.json")
            Path(f_ok).write_text(json.dumps(spacious), encoding="utf-8")
            r_ok = run_py(SCH_CHECK, "audit", f_ok, "--check-annotations", "--strict")
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)

    def test_pvt17_multi_rail_generator_and_readonly_default(self):
        import inspect
        import importlib.util

        net_tool = str(Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "netlist_tool.py")
        vb_path = Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "vb_helpers.py"
        spec = importlib.util.spec_from_file_location("vb_helpers_chk", vb_path)
        vb_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vb_mod)

        # Visual inspection helper MUST default to read-only ('r') mode
        sig = inspect.signature(vb_mod.open_and_fit_schematic)
        self.assertEqual(sig.parameters["mode"].default, "r")
        self.assertTrue(hasattr(vb_mod, "read_maestro_corners_and_vars"))

        with tempfile.TemporaryDirectory() as td:
            mat_f = os.path.join(td, "corners_17.json")
            r17 = run_py(
                net_tool, "pvt17",
                "--rail", "VDD=1.00,0.90,1.10",
                "--rail", "VDDH=2.50,2.25,2.75",
                "--fixed", "IBIAS=50u",
                "--sections", "tt=corner_tt,ss=corner_ss,ff=corner_ff,sf=corner_sf,fs=corner_fs",
                "--out", mat_f,
            )
            self.assertEqual(r17.returncode, 0, r17.stdout + r17.stderr)
            mat = json.loads(Path(mat_f).read_text(encoding="utf-8"))
            self.assertEqual(len(mat), 17)
            self.assertEqual(mat["tt_vnom_85"]["temp"], 85)
            self.assertEqual(mat["tt_vnom_85"]["params"]["VDD"], "1.00")
            self.assertEqual(mat["tt_vnom_85"]["params"]["VDDH"], "2.50")
            self.assertEqual(mat["ss_vlow_m40"]["temp"], -40)
            self.assertEqual(mat["ss_vlow_m40"]["params"]["VDD"], "0.90")
            self.assertEqual(mat["ss_vlow_m40"]["params"]["VDDH"], "2.25")
            self.assertEqual(mat["fs_vhigh_125"]["temp"], 125)
            self.assertEqual(mat["fs_vhigh_125"]["params"]["VDD"], "1.10")
            self.assertEqual(mat["fs_vhigh_125"]["params"]["VDDH"], "2.75")

            # Feed corners_17.json into `netlist_tool.py corners`
            sample_scs = os.path.join(td, "tb.scs")
            Path(sample_scs).write_text(
                'simulator lang=spectre\nparameters VDD=1.00 VDDH=2.50 IBIAS=50u\n'
                'include "models.scs" section=corner_tt\nsimulatorOptions options temp=27\ndcOp dc\n',
                encoding="utf-8",
            )
            out_corners = os.path.join(td, "out17")
            rc = run_py(net_tool, "corners", sample_scs, "--matrix", mat_f, "--out-dir", out_corners)
            self.assertEqual(rc.returncode, 0, rc.stdout + rc.stderr)
            self.assertEqual(len(list(Path(out_corners).glob("*.scs"))), 17)

    def test_ftlimit_feedback_adcdiag_dsm_rf_buckcomp_and_space(self):
        with tempfile.TemporaryDirectory() as td:
            # 1. ftlimit + lut --vsb on a synthetic LUT
            lut_p = os.path.join(td, "n_lut.csv")
            with open(lut_p, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["l", "vgs", "gm_id", "id_w", "ft", "gm_gds"])
                for vgs, gmid, idw, ft in [
                    (0.2, 26.0, 0.4e-6, 3e9),
                    (0.3, 21.0, 2.5e-6, 15e9),
                    (0.4, 16.0, 15.0e-6, 45e9),
                    (0.5, 12.0, 50.0e-6, 80e9),
                    (0.6, 9.0,  110.0e-6, 100e9),
                    (0.7, 6.5,  190.0e-6, 110e9),
                ]:
                    w.writerow([0.1, vgs, gmid, idw, ft, 20.0])

            r_vsb = run_py(ANALOG_CALC, "lut", "--table", lut_p, "--l", "0.1", "--gm-id", "14", "--vsb", "0.4")
            self.assertEqual(r_vsb.returncode, 0, r_vsb.stderr)
            self.assertIn("vgs_with_vsb", r_vsb.stdout)

            r_ft = run_py(ANALOG_CALC, "ftlimit", "--table", lut_p, "--l", "0.1", "--f-target", "100e9", "--cl", "30f", "--vdd", "1.0")
            self.assertEqual(r_ft.returncode, 0, r_ft.stderr)
            self.assertIn("max speed-efficiency fT*(gm/ID)", r_ft.stdout)
            self.assertIn("g3=0 HD3-null", r_ft.stdout)
            self.assertIn("SELF-LOADING WALL", r_ft.stdout)
            self.assertIn("Quarter-rate 4-way", r_ft.stdout)

            # 2. Bilateral feedback & reverse noise budget
            r_fb = run_py(ANALOG_CALC, "feedback", "--mode", "tia", "--gm", "15m", "--ro", "3k",
                          "--rf", "2k", "--cf", "20f", "--cin", "120f", "--cl", "40f", "--in-rms-max", "500n", "--bw", "5e9")
            self.assertEqual(r_fb.returncode, 0, r_fb.stderr)
            self.assertIn("bilateral direct leak rho(0)", r_fb.stdout)
            self.assertIn("Blackman Zin_cl(0)", r_fb.stdout)
            self.assertIn("Reverse Noise Budget", r_fb.stdout)

            # 3A. Polar Static vs Dynamic harmonic decomposition
            import math as _m
            st_csv = os.path.join(td, "adc_static.csv")
            dy_csv = os.path.join(td, "adc_dynamic.csv")
            fs_t, fin_t = 100e6, 7.03125e6
            with open(st_csv, "w", newline="", encoding="utf-8") as f1, open(dy_csv, "w", newline="", encoding="utf-8") as f2:
                w1, w2 = csv.writer(f1), csv.writer(f2)
                w1.writerow(["time", "v"])
                w2.writerow(["time", "v"])
                for i in range(256):
                    t = i / fs_t
                    th = 2.0 * _m.pi * fin_t * t + 0.37
                    w1.writerow([f"{t:.12e}", f"{_m.cos(th) + 0.025 * _m.cos(3 * th):.10f}"])
                    w2.writerow([f"{t:.12e}", f"{_m.cos(th) + 0.025 * _m.sin(3 * th):.10f}"])

            r_st = run_py(ANALOG_CALC, "adcdiag", st_csv)
            self.assertEqual(r_st.returncode, 0, r_st.stderr)
            self.assertIn("STATIC-DOMINATED", r_st.stdout)

            r_dy = run_py(ANALOG_CALC, "adcdiag", dy_csv)
            self.assertEqual(r_dy.returncode, 0, r_dy.stderr)
            self.assertIn("DYNAMIC-DOMINATED", r_dy.stdout)

            # 3B. Foreground bit-weight calibration on a sub-radix redundant SAR ([112, 64, 32, 16, 8, 4, 2, 1]: -12.5% MSB weight)
            cal_csv = os.path.join(td, "sar_bits.csv")
            true_w = [112.0, 64.0, 32.0, 16.0, 8.0, 4.0, 2.0, 1.0]  # sub-radix MSB (< 127 sum of lower bits -> zero information loss!)
            tot_w = sum(true_w)
            with open(cal_csv, "w", newline="", encoding="utf-8") as fc:
                wc = csv.writer(fc)
                bnames = [f"b{7-k}" for k in range(8)]
                wc.writerow(["time"] + bnames)
                for i in range(256):
                    t = i / fs_t
                    vin = 0.5 + 0.44 * _m.cos(2.0 * _m.pi * fin_t * t)
                    rem = vin * tot_w
                    bits = []
                    for wk in true_w:
                        if rem >= wk:
                            bits.append(1)
                            rem -= wk
                        else:
                            bits.append(0)
                    wc.writerow([f"{t:.12e}"] + bits)
            r_cal = run_py(ANALOG_CALC, "adcdiag", cal_csv, "--bit-cols", ",".join(bnames))
            self.assertEqual(r_cal.returncode, 0, r_cal.stderr)
            self.assertIn("uncalibrated SNDR / ENOB", r_cal.stdout)
            # Calibrated ENOB must approach 8-bit ideal (> 7.5 bits) despite 10% MSB error!
            m_enob = [ln for ln in r_cal.stdout.splitlines() if "SNDR (SINAD) / ENOB" in ln][0]
            cal_enob = float(m_enob.split("/")[2].split()[0])
            self.assertGreater(cal_enob, 7.5)

            # 4. Schreier DSM + CT-DSM ELD & NRZ jitter
            r_dsm = run_py(ANALOG_CALC, "dsm", "--order", "3", "--osr", "64", "--bits", "1",
                           "--bw", "20e3", "--opt-zeros", "--ct", "--eld-ui", "0.5", "--jitter", "2p")
            self.assertEqual(r_dsm.returncode, 0, r_dsm.stderr)
            self.assertIn("optimized Chebyshev zeros (+8.0 dB)", r_dsm.stdout)
            self.assertIn("k0 = tau_d / Ts = 0.500", r_dsm.stdout)

            # 5. Wideband RF .s2p stability (50 MHz unstable choke vs 5 GHz stable) + PA + Current-Mode Buck
            s2p_f = os.path.join(td, "lna.s2p")
            Path(s2p_f).write_text(
                "# MHZ S MA R 50\n"
                "50   0.96 -10  6.5 140  0.28 45  0.94 -15\n"
                "5000 0.12 -30  4.5  85  0.03 20  0.22 -40\n",
                encoding="utf-8",
            )
            r_rf = run_py(ANALOG_CALC, "rf", "--s2p", s2p_f, "--pa", "--class-mode", "ab",
                          "--differential", "--vdd", "1.2", "--vknee", "0.15", "--pout-dbm", "18", "--f0", "28e9")
            self.assertEqual(r_rf.returncode, 0, r_rf.stderr)
            self.assertIn("FAIL: POTENTIALLY UNSTABLE", r_rf.stdout)
            self.assertIn("On-chip Balun", r_rf.stdout)

            r_bk = run_py(ANALOG_CALC, "buckcomp", "--mode", "current", "--vin", "1.8", "--vout", "1.2",
                          "--fsw", "10e6", "--l", "470n", "--cout", "2.2u")
            self.assertEqual(r_bk.returncode, 0, r_bk.stderr)
            self.assertIn("SUBHARMONIC RISK (D>=0.5)", r_bk.stdout)

            # 6. Search-space boundary clustering, dead-knob check & pre-PEX survival check
            sp_f = os.path.join(td, "spec.json")
            Path(sp_f).write_text(json.dumps({
                "cell": "ota", "conditions": ["nominal"],
                "metrics": [{"name": "GBW", "unit": "MHz", "min": 50.0}, {"name": "PM", "unit": "deg", "min": 60.0}],
            }), encoding="utf-8")
            res_f = os.path.join(td, "res.csv")
            Path(res_f).write_text("metric,condition,value\nGBW,nominal,56.0\nPM,nominal,68.0\n", encoding="utf-8")
            hist_f = os.path.join(td, "hist.csv")
            with open(hist_f, "w", newline="", encoding="utf-8") as fh:
                wh = csv.writer(fh)
                wh.writerow(["run_id", "ITAIL", "LDUM", "fom"])
                for k, (it, ld, fv) in enumerate([
                    ("20u", "0.45u", 100), ("40u", "0.20u", 180), ("80u", "0.40u", 310),
                    ("98u", "0.20u", 420), ("99u", "0.50u", 425), ("99.5u", "0.30u", 428),
                ]):
                    wh.writerow([f"r{k}", it, ld, fv])
            r_sp = run_py(SPEC_CHECK, "space", "--bounds", "ITAIL:10u:100u,LDUM:0.1u:0.6u",
                          "--history", hist_f, "--objective", "fom", "--maximize", "--top-k", "3",
                          "--spec", sp_f, "--results", res_f, "--pex-shift", "GBW:-20%,PM:-5")
            self.assertEqual(r_sp.returncode, 0, r_sp.stderr)
            self.assertIn("UPPER-BOUND CLUSTER", r_sp.stdout)
            self.assertIn("LOW IMPACT (dead knob)", r_sp.stdout)
            self.assertIn("PEX WILL FAIL", r_sp.stdout)


class TestCanvasImportAudit(unittest.TestCase):
    def test_catches_digitization_polarity_bug_and_converts_clean(self):
        CANVAS_TOOL = os.path.join(SKILLS, "virtuoso-design-sim", "scripts", "canvas_import_audit.py")
        # Synthetic JSON schematic export with a PMOS-tail -> NMOS-drains digitization bug; the project is held as a
        # JSON string in a wrapper next to a small metadata object
        buggy = {
            "meta": {"name": "Buggy RFC", "description": "synthetic test circuit"},
            "project": json.dumps({
                "topDocumentId": "doc1",
                "documents": [{
                    "id": "doc1",
                    "name": "dut",
                    "instances": [
                        {"id": "VDD1", "type": "vdd-port", "coordinate": [400, 100]},
                        {"id": "GND1", "type": "ground", "coordinate": [400, 400]},
                        {"id": "M_TAIL", "name": "M1", "type": "pmos", "coordinate": [400, 160]},
                        {"id": "M_IN1", "name": "M2", "type": "nmos", "coordinate": [350, 240]},
                        {"id": "M_IN2", "name": "M3", "type": "nmos", "coordinate": [450, 240]},
                        {"id": "P_IN1", "type": "port", "coordinate": [320, 240]},
                        {"id": "P_IN2", "type": "port", "coordinate": [480, 240]},
                    ],
                    "routes": [
                        {"start": {"terminal": ["VDD1", "P"]}, "end": {"terminal": ["M_TAIL", "S"]}},
                        {"start": {"terminal": ["M_TAIL", "G"]}, "end": {"terminal": ["GND1", "0"]}},
                        {"start": {"terminal": ["M_TAIL", "D"]}, "end": {"terminal": ["M_IN1", "D"]}},
                        {"start": {"terminal": ["M_TAIL", "D"]}, "end": {"terminal": ["M_IN2", "D"]}},
                        {"start": {"terminal": ["P_IN1", "P"]}, "end": {"terminal": ["M_IN1", "G"]}},
                        {"start": {"terminal": ["P_IN2", "P"]}, "end": {"terminal": ["M_IN2", "G"]}},
                        {"start": {"terminal": ["M_IN1", "S"]}, "end": {"terminal": ["GND1", "0"]}},
                        {"start": {"terminal": ["M_IN2", "S"]}, "end": {"terminal": ["GND1", "0"]}},
                    ],
                }],
            }),
        }
        with tempfile.TemporaryDirectory() as td:
            bf = os.path.join(td, "buggy.json")
            Path(bf).write_text(json.dumps(buggy), encoding="utf-8")
            rc = run_py(CANVAS_TOOL, "critique", bf, "--strict")
            self.assertNotEqual(rc.returncode, 0)
            self.assertIn("DIGITIZATION_POLARITY_BUG", rc.stdout)
            self.assertIn("UNSIZED_BLUEPRINT", rc.stdout)
            self.assertIn("=== Schematic export critique: Buggy RFC\n", rc.stdout)     # no author line when none is given
            self.assertIn("description: synthetic test circuit", rc.stdout)

            # The same project as a plain file with a top-level `documents` list
            plain = os.path.join(td, "plain.json")
            Path(plain).write_text(buggy["project"], encoding="utf-8")
            rp = run_py(CANVAS_TOOL, "critique", plain)
            self.assertEqual(rp.returncode, 0, rp.stdout + rp.stderr)
            self.assertIn("DIGITIZATION_POLARITY_BUG", rp.stdout)

            # Fix M_IN1, M_IN2 to PMOS (sources on M_TAIL.D, drains on GND1) and add explicit W/L
            fixed_proj = json.loads(buggy["project"])
            doc = fixed_proj["documents"][0]
            for ins in doc["instances"]:
                if ins["id"] in ("M_IN1", "M_IN2"):
                    ins["type"] = "pmos"
                    ins["parameters"] = {"w": "4u", "l": "180n", "nf": "2", "m": "1"}
                elif ins["id"] == "M_TAIL":
                    ins["parameters"] = {"w": "8u", "l": "360n", "nf": "4", "m": "1"}
            doc["routes"][2] = {"start": {"terminal": ["M_TAIL", "D"]}, "end": {"terminal": ["M_IN1", "S"]}}
            doc["routes"][3] = {"start": {"terminal": ["M_TAIL", "D"]}, "end": {"terminal": ["M_IN2", "S"]}}
            doc["routes"][6] = {"start": {"terminal": ["M_IN1", "D"]}, "end": {"terminal": ["GND1", "0"]}}
            doc["routes"][7] = {"start": {"terminal": ["M_IN2", "D"]}, "end": {"terminal": ["GND1", "0"]}}
            buggy["project"] = json.dumps(fixed_proj)
            ff = os.path.join(td, "fixed.json")
            mf = os.path.join(td, "manifest.json")
            Path(ff).write_text(json.dumps(buggy), encoding="utf-8")
            rc2 = run_py(CANVAS_TOOL, "critique", ff, "--strict")
            self.assertEqual(rc2.returncode, 0, rc2.stdout + rc2.stderr)
            rm = run_py(CANVAS_TOOL, "manifest", ff, "--out", mf, "--promote-rails")
            self.assertEqual(rm.returncode, 0, rm.stdout + rm.stderr)
            man = json.loads(Path(mf).read_text(encoding="utf-8"))
            self.assertEqual(man["schema"], "virtuoso-bridge-exact-schematic-v1")
            self.assertEqual(len(man["circuits"][0]["instances"]), 3)


def bridge_installed():
    try:
        import virtuoso_bridge  # noqa: F401
    except ImportError:
        return False
    return True


def _load_symbol_gen():
    import importlib.util

    sym_path = Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "symbol_gen.py"
    spec = importlib.util.spec_from_file_location("symbol_gen_mod", sym_path)
    sg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sg)
    return sg


class TestWave3PublicationSymbolsParcapAndDualPath(unittest.TestCase):
    def test_symbol_gen_four_side_pin_rules(self):
        # Pin placement is pure Python: it runs without the virtuoso_bridge package
        sg = _load_symbol_gen()
        terms = [
            {"name": "VDD", "direction": "inputOutput"},
            {"name": "VSS", "direction": "inputOutput"},
            {"name": "IBIAS_PROP", "direction": "input"},
            {"name": "ISINK_CAL", "direction": "output"},
            {"name": "CK_IN", "direction": "input"},
            {"name": "B0", "direction": "input"},
            {"name": "OUTP", "direction": "output"},
        ]
        sides = sg.classify_pins(terms)
        self.assertEqual([t["name"] for t in sides["top"]], ["IBIAS_PROP", "VDD"])

        # Dual-path loop: proportional before integral on either side; their bias currents go on top
        dual = sg.classify_pins([
            {"name": "VCTRL_I", "direction": "input"},
            {"name": "VCTRL_P", "direction": "input"},
            {"name": "IPROP", "direction": "input"},
            {"name": "IINT", "direction": "input"},
        ])
        self.assertEqual([t["name"] for t in dual["left"]], ["VCTRL_P", "VCTRL_I"])
        self.assertEqual([t["name"] for t in dual["top"]], ["IINT", "IPROP"])
        dual_out = sg.classify_pins([{"name": "VCTRL_I", "direction": "output"},
                                     {"name": "VCTRL_P", "direction": "output"}])
        self.assertEqual([t["name"] for t in dual_out["right"]], ["VCTRL_P", "VCTRL_I"])
        self.assertEqual([t["name"] for t in sides["bottom"]], ["ISINK_CAL", "VSS"])
        self.assertEqual([t["name"] for t in sides["left"]], ["CK_IN", "B0"])
        self.assertEqual([t["name"] for t in sides["right"]], ["OUTP"])

    @unittest.skipUnless(bridge_installed(), "symbol_gen builds its drawing operations with the virtuoso_bridge package, which is not installed "
                                             "(run with the Python of the virtuoso-bridge-lite .venv to include this test)")
    def test_symbol_gen_archetypes(self):
        sg = _load_symbol_gen()
        # Exercise all symbol archetypes
        for cell_nm, exp_arch, sample_terms in [
            ("blk_inv", "inv", [{"name": "A", "direction": "input"}, {"name": "Y", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_nand2", "nand", [{"name": "A", "direction": "input"}, {"name": "B", "direction": "input"}, {"name": "Y", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_cp", "cp", [{"name": "UP", "direction": "input"}, {"name": "DN", "direction": "input"}, {"name": "CP_OUT", "direction": "output"}, {"name": "IBIAS", "direction": "input"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_qvco", "vco", [{"name": "VCTRL", "direction": "input"}, {"name": "CK_I", "direction": "output"}, {"name": "IBIAS", "direction": "input"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_summer", "summer", [{"name": "IN1", "direction": "input"}, {"name": "IN2", "direction": "input"}, {"name": "OUT", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_slicer", "slicer", [{"name": "INP", "direction": "input"}, {"name": "INN", "direction": "input"}, {"name": "CLK", "direction": "input"}, {"name": "OUTP", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_pfd", "pfd", [{"name": "FREF", "direction": "input"}, {"name": "FB", "direction": "input"}, {"name": "UP", "direction": "output"}, {"name": "DN", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_dualpath_lf", "lpf", [{"name": "UP", "direction": "input"}, {"name": "VCTRL_P", "direction": "output"}, {"name": "VCTRL_I", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_mmd", "div", [{"name": "CK_IN", "direction": "input"}, {"name": "CK_FB", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
            ("blk_dff", "dff", [{"name": "CK", "direction": "input"}, {"name": "D", "direction": "input"}, {"name": "Q", "direction": "output"}, {"name": "VDD", "direction": "inputOutput"}, {"name": "VSS", "direction": "inputOutput"}]),
        ]:
            arch, ops = sg.build_symbol_skill_ops(cell_nm, sample_terms)
            self.assertEqual(arch, exp_arch)
            joined = "\n".join(ops)
            self.assertIn("schSymbolToPinList(", joined)

    def test_vb_helpers_collinear_wire_dedup_and_readonly_maestro(self):
        import importlib.util

        vb_path = Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "vb_helpers.py"
        spec = importlib.util.spec_from_file_location("vb_helpers_w3", vb_path)
        vb_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vb_mod)

        sk = vb_mod.wire_and_glued_label([(1.0, 2.5), (2.0, 2.5), (2.0, 2.5), (3.5, 2.5)], "UP", 1.75, 2.5)
        self.assertIn("list(list(1 2.5) list(3.5 2.5))", sk)
        self.assertTrue(callable(vb_mod.open_maestro_results_readonly))
        self.assertTrue(callable(vb_mod.set_lvs_ignore_cap))

    def test_audit_dut_allows_lvs_ignore_cap_and_rejects_unmarked_ideal_cap(self):
        import importlib.util

        ad_path = Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "audit_dut.py"
        spec = importlib.util.spec_from_file_location("audit_dut_mod", ad_path)
        ad = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ad)

        policy = {"blocks": ["work_lib/top"], "leaves": {"pdk_lib/nmos": "transistor"}}
        good_db = {
            ("work_lib", "top"): {
                "instances": [
                    {"name": "MN1", "lib": "pdk_lib", "cell": "nmos", "view": "symbol", "params": {}},
                    {"name": "INC1", "lib": "basic", "cell": "noConn", "view": "symbol", "params": {}},
                    {"name": "CPAR1", "lib": "analogLib", "cell": "cap", "view": "symbol", "params": {"c": "4.5f", "lvsIgnore": True}},
                ]
            }
        }
        msg = ad.audit_dut("work_lib", "top", policy, lambda l, c: good_db[(l, c)])
        self.assertIn("1 lvsIgnore parasitic caps", msg)

        bad_db = {
            ("work_lib", "top"): {
                "instances": [
                    {"name": "MN1", "lib": "pdk_lib", "cell": "nmos", "view": "symbol", "params": {}},
                    {"name": "C_IDEAL", "lib": "analogLib", "cell": "cap", "view": "symbol", "params": {"c": "1p"}},
                ]
            }
        }
        with self.assertRaises(ValueError):
            ad.audit_dut("work_lib", "top", policy, lambda l, c: bad_db[(l, c)])

    def test_layout_check_catches_floating_parallel_tg_island(self):
        with tempfile.TemporaryDirectory() as td:
            # MP_EQ and MN_EQ share net FLOATING_L on S (2 terminals -> Virtuoso schCheck stays silent!), while D drives INV_BAR
            tg_bad = {
                "instances": [
                    {"name": "MP_EQ", "cell": "pmos_core", "xy": [4.0, 3.0], "orient": "R90", "bBox": [[3.75, 2.75], [4.25, 3.25]],
                     "terms": {"S": "FLOATING_L", "D": "EQ_OUT", "G": "VSS", "B": "VDD"}},
                    {"name": "MN_EQ", "cell": "nmos_core", "xy": [4.0, 1.5], "orient": "R270", "bBox": [[3.75, 1.25], [4.25, 1.75]],
                     "terms": {"S": "FLOATING_L", "D": "EQ_OUT", "G": "VDD", "B": "VSS"}},
                    {"name": "INV_BAR", "cell": "inv_cell", "xy": [6.5, 2.25], "orient": "R0", "bBox": [[6.0, 1.75], [7.0, 2.75]],
                     "terms": {"A": "EQ_OUT", "Y": "OUTB", "VDD": "VDD", "VSS": "VSS"}},
                ],
                "pins": [{"name": "IN_SIG", "direction": "input", "xy": [1.0, 2.25]},
                         {"name": "OUTB", "direction": "output", "xy": [8.0, 2.25]}],
                "wires": [],
            }
            f_bad = os.path.join(td, "tg_bad.json")
            Path(f_bad).write_text(json.dumps(tg_bad), encoding="utf-8")
            r_bad = run_py(SCH_CHECK, "audit", f_bad)
            self.assertNotEqual(r_bad.returncode, 0)
            self.assertIn("Undriven parallel MOS/transmission-gate island on net 'FLOATING_L'", r_bad.stdout)

            # Connect S to input pin IN_SIG -> CLEAN!
            tg_bad["instances"][0]["terms"]["S"] = "IN_SIG"
            tg_bad["instances"][1]["terms"]["S"] = "IN_SIG"
            f_ok = os.path.join(td, "tg_ok.json")
            Path(f_ok).write_text(json.dumps(tg_bad), encoding="utf-8")
            r_ok = run_py(SCH_CHECK, "audit", f_ok)
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)

    def test_parcap_netlist_dualpath_pll_meter_lut_and_pvt17_proc_pas(self):
        SERDES_CALC = os.path.join(SKILLS, "analog-design-methodology", "scripts", "serdes_calc.py")
        NET_TOOL = os.path.join(SKILLS, "virtuoso-design-sim", "scripts", "netlist_tool.py")
        with tempfile.TemporaryDirectory() as td:
            # 1. parcap --netlist (must ignore existing CPAR_* so re-running is idempotent!)
            scs = os.path.join(td, "ring.scs")
            Path(scs).write_text(
                "simulator lang=spectre\n"
                "subckt dcell INP INN OUTP OUTN VDD VSS\n"
                "  MP1 (OUTP INP VDD VDD) pmos_core l=180n w=6u m=1\n"
                "  MN1 (OUTP INP VSS VSS) nmos_core l=180n w=4u m=1\n"
                "  CPAR_OLD (OUTP VSS) capacitor c=5f\n"
                "ends dcell\n",
                encoding="utf-8",
            )
            rp = run_py(ANALOG_CALC, "parcap", "--netlist", scs)
            self.assertEqual(rp.returncode, 0, rp.stderr)
            self.assertIn("OUTP", rp.stdout)
            self.assertIn("C_par(fF)", rp.stdout)

            # 2. Meter-to-micron LUT matching (--l 180n against l=0.18 in CSV)
            lut_f = os.path.join(td, "lut_um.csv")
            Path(lut_f).write_text("l,vgs,gm_id,id_w,ft,gm_gds\n0.18,0.35,18.0,6e-6,12e9,30\n0.18,0.5,12.0,30e-6,25e9,25\n", encoding="utf-8")
            rl = run_py(ANALOG_CALC, "lut", "--table", lut_f, "--l", "180n", "--gm-id", "15", "--id", "120u")
            self.assertEqual(rl.returncode, 0, rl.stderr)
            self.assertIn("W = ID/(ID/W)", rl.stdout)

            # 3. serdes_calc.py pll --dual-path (--design + evaluate + closed-loop jitter budget)
            pn_f = os.path.join(td, "vco_pn.csv")
            Path(pn_f).write_text("freq,l_dbc\n1e5,-45\n1e6,-72\n1e7,-102\n1e8,-122\n5e8,-136\n", encoding="utf-8")
            rd1 = run_py(SERDES_CALC, "pll", "--dual-path", "--design", "--fc", "20e6", "--pm", "68",
                         "--kvco", "2.6e9", "--kvco-p", "1.5e9", "--icp", "300e-6", "--iki", "50e-6",
                         "--n", "44", "--fref", "250e6", "--vco-pn", pn_f, "--inband", "-110")
            self.assertEqual(rd1.returncode, 0, rd1.stderr)
            self.assertIn("Dual-path PLL synthesis", rd1.stdout)
            self.assertIn("Closed-loop noise budget", rd1.stdout)

            # 4. netlist_tool.py pvt17 with {proc_mos} & {proc_pas} (tt passives for sf/fs!)
            mat_f = os.path.join(td, "pvt18.json")
            rn = run_py(NET_TOOL, "pvt17", "--rail", "VDD=1.00,0.90,1.10", "--include-tt27",
                        "--include-tpl", 'include "m.scs" section=mos_{proc_mos}',
                        "--include-tpl", 'include "m.scs" section=res_{proc_pas}', "--out", mat_f)
            self.assertEqual(rn.returncode, 0, rn.stderr)
            mat = json.loads(Path(mat_f).read_text(encoding="utf-8"))
            self.assertEqual(len(mat), 18)
            self.assertIn('include "m.scs" section=mos_sf', mat["sf_vlow_m40"]["add_include"])
            self.assertIn('include "m.scs" section=res_tt', mat["sf_vlow_m40"]["add_include"])
            self.assertIn('include "m.scs" section=res_ss', mat["ss_vlow_m40"]["add_includes" if "add_includes" in mat["ss_vlow_m40"] else "add_include"])

    def test_wave_plot_eye_pam4_tran_bode_hist_and_export_view_image(self):
        import importlib.util
        import math as _m
        import struct as _st

        WAVE_PLOT = os.path.join(SKILLS, "virtuoso-design-sim", "scripts", "wave_plot.py")
        EXP_IMG = os.path.join(SKILLS, "virtuoso-design-sim", "scripts", "export_view_image.py")
        vb_path = Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "vb_helpers.py"
        spec = importlib.util.spec_from_file_location("vb_helpers_img", vb_path)
        vb_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vb_mod)
        self.assertTrue(callable(vb_mod.export_view_image))

        rh = run_py(EXP_IMG, "-h")
        self.assertEqual(rh.returncode, 0, rh.stderr)
        self.assertIn("--theme", rh.stdout)

        def check_png(path_s: str, w_exp: int, h_exp: int):
            b = Path(path_s).read_bytes()
            self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
            w_act, h_act = _st.unpack(">II", b[16:24])
            self.assertEqual((w_act, h_act), (w_exp, h_exp))

        with tempfile.TemporaryDirectory() as td:
            # 1. NRZ & PAM4 eye + multi-panel tran CSV
            w_csv = os.path.join(td, "wave.csv")
            ui = 50e-12
            with open(w_csv, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["time", "CK_P", "CK_N", "PAM4_SIG"])
                lfsr = 0x7F
                sym_prev = 0.0
                sym_cur = 0.0
                for k in range(800):
                    t = k * (ui / 8.0)
                    if k % 8 == 0:
                        b0 = lfsr & 1
                        lfsr = (lfsr >> 1) | (((lfsr ^ (lfsr >> 1)) & 1) << 6)
                        b1 = lfsr & 1
                        lfsr = (lfsr >> 1) | (((lfsr ^ (lfsr >> 1)) & 1) << 6)
                        sym_prev = sym_cur
                        sym_cur = (-0.45, -0.15, 0.15, 0.45)[b0 * 2 + b1]
                    u_in = (k % 8) / 8.0
                    s_step = 0.5 - 0.5 * _m.cos(_m.pi * u_in)
                    p4 = sym_prev + s_step * (sym_cur - sym_prev)
                    ck = 0.45 * _m.sin(2.0 * _m.pi * t / (2.0 * ui))
                    w.writerow([f"{t:.12e}", f"{0.45 + ck:.6f}", f"{0.45 - ck:.6f}", f"{p4:.6f}"])

            p_eye = os.path.join(td, "eye_nrz.png")
            r_e1 = run_py(WAVE_PLOT, "eye", w_csv, "--signal", "CK_P-CK_N", "--width", "800", "--height", "500", "--out", p_eye)
            self.assertEqual(r_e1.returncode, 0, r_e1.stderr)
            self.assertIn("EW =", r_e1.stdout)
            check_png(p_eye, 800, 500)

            p_p4 = os.path.join(td, "eye_pam4.png")
            r_e2 = run_py(WAVE_PLOT, "eye", w_csv, "--signal", "PAM4_SIG", "--ui", "50p", "--pam", "4", "--theme", "paper", "--width", "800", "--height", "500", "--out", p_p4)
            self.assertEqual(r_e2.returncode, 0, r_e2.stderr)
            self.assertIn("PAM4 EH=", r_e2.stdout)
            check_png(p_p4, 800, 500)

            p_tr = os.path.join(td, "tran.png")
            r_tr = run_py(WAVE_PLOT, "tran", w_csv, "--signals", "CK_P,CK_N;PAM4_SIG", "--width", "800", "--height", "500", "--out", p_tr)
            self.assertEqual(r_tr.returncode, 0, r_tr.stderr)
            check_png(p_tr, 800, 500)

            # 2. Bode & Histogram
            b_csv = os.path.join(td, "pn.csv")
            Path(b_csv).write_text("freq,l_dbc\n1e4,-10\n1e5,-40\n1e6,-70\n1e7,-100\n1e8,-122\n", encoding="utf-8")
            p_bd = os.path.join(td, "bode.png")
            r_bd = run_py(WAVE_PLOT, "bode", b_csv, "--signals", "l_dbc", "--width", "800", "--height", "500", "--out", p_bd)
            self.assertEqual(r_bd.returncode, 0, r_bd.stderr)
            check_png(p_bd, 800, 500)

            p_hi = os.path.join(td, "hist.png")
            r_hi = run_py(WAVE_PLOT, "hist", w_csv, "--col", "PAM4_SIG", "--min", "-0.6", "--max", "0.6", "--width", "800", "--height", "500", "--out", p_hi)
            self.assertEqual(r_hi.returncode, 0, r_hi.stderr)
            check_png(p_hi, 800, 500)

    def test_setup_maestro_spec_formatting_min_max_range(self):
        import importlib.util

        vb_path = Path(SKILLS) / "virtuoso-design-sim" / "scripts" / "vb_helpers.py"
        spec = importlib.util.spec_from_file_location("vb_helpers_spec", vb_path)
        vb_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vb_mod)

        captured: list[str] = []

        class _Res:
            errors: list[str] = []
            output = "t"

        class _DummyClient:
            def execute_skill(self, code: str, timeout: int = 60):
                captured.append(code)
                return _Res()

        vb_mod.setup_maestro(
            _DummyClient(),
            "work_lib",
            "tb_demo",
            "MAIN_TEST",
            specs={
                "F_LOCK": ("range", "10.989 11.011"),
                "VCTRL": ("range", ("0.18", "0.72")),
                "RIPPLE": ("max", "3.5"),
                "PM": ("min", "56.0"),
            },
        )
        self.assertEqual(len(captured), 1)
        sk = captured[0]
        self.assertIn('?range list("10.989" "11.011")', sk)
        self.assertIn('?range list("0.18" "0.72")', sk)
        self.assertIn('?lt "3.5"', sk)
        self.assertIn('?gt "56.0"', sk)
        self.assertIn('unless(maeSetSpec(', sk)

        with self.assertRaises(ValueError):
            vb_mod.setup_maestro(
                _DummyClient(),
                "work_lib",
                "tb_demo",
                "MAIN_TEST",
                specs={"BAD_RANGE": ("range", "10.5")},
            )


if __name__ == "__main__":
    unittest.main()
