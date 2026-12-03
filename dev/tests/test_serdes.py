"""Offline tests for serdes_calc.py against closed-form answers."""
import math
import unittest

from test_scripts import grab, run, write_csv


def sc(*args):
    return run("serdes_calc.py", *args)


class TestBerJitter(unittest.TestCase):
    def test_q_ber(self):
        code, out = sc("ber", "--ber", "1e-12")
        self.assertAlmostEqual(grab(r"Q needed\s+([\d.]+)", out), 7.034, delta=0.01)
        code, out = sc("ber", "--q", "7.034")
        self.assertAlmostEqual(grab(r"BER\s+([\d.e+-]+)", out), 1e-12, delta=5e-14)

    def test_eye_to_ber(self):
        # half eye 10 mV - 3 mV offset = 7 mV, sigma 1 mV -> Q = 7 -> BER = 1.28e-12
        code, out = sc("ber", "--eye-h", "20m", "--sigma", "1m", "--offset", "3m")
        self.assertAlmostEqual(grab(r"Q\s+([\d.]+)\n", out), 7.0, delta=0.01)
        self.assertAlmostEqual(grab(r"BER\s+([\d.e+-]+)", out), 1.28e-12, delta=2e-14)

    def test_pam4_factor(self):
        code, out = sc("ber", "--q", "3", "--pam", "4")
        self.assertAlmostEqual(grab(r"BER\s+([\d.e+-]+)", out), 0.75 * 0.5 * math.erfc(3 / math.sqrt(2)), delta=1e-6)

    def test_tj(self):
        code, out = sc("tj", "--rj", "0.6p,0.8p", "--dj", "2p,3p", "--ber", "1e-12", "--ui", "31.25p")
        # RJ rss = 1 ps -> TJ = 5 + 14.07 = 19.07 ps
        self.assertAlmostEqual(grab(r"TJ pp\s+([\d.]+) ps", out), 19.07, delta=0.02)
        self.assertAlmostEqual(grab(r"horizontal eye opening\s+([\d.]+) UI", out), 1 - 19.07 / 31.25, delta=0.002)


class TestEye(unittest.TestCase):
    def test_pda_and_dfe(self):
        code, out = sc("eye", "--cursors", "0.05,0.6,0.2,0.1")
        self.assertAlmostEqual(grab(r"half eye height \(PAM2\)\s+([\d.]+)", out), 0.25, delta=1e-3)
        code, out = sc("eye", "--cursors", "0.05,0.6,0.2,0.1", "--dfe", "2", "--sigma", "0.05")
        self.assertAlmostEqual(grab(r"half eye height \(PAM2\)\s+([\d.]+)", out), 0.55, delta=1e-3)
        self.assertAlmostEqual(grab(r"Q = .*?\s+([\d.]+)\n", out), 11.0, delta=0.01)

    def test_ffe_convolution(self):
        # [0,1,0.5] * [1,-0.5] = [0,1,0,-0.25]
        code, out = sc("eye", "--cursors", "0,1,0.5", "--ffe=1,-0.5")
        self.assertAlmostEqual(grab(r"half eye height \(PAM2\)\s+([\d.]+)", out), 0.75, delta=1e-3)
        self.assertIn("sum|c| != 1", out)

    def test_pam4_and_closed(self):
        code, out = sc("eye", "--cursors", "0.9,0.1", "--pam", "4")
        self.assertAlmostEqual(grab(r"half eye height \(PAM4\)\s+([\d.]+)", out), 0.2, delta=1e-3)
        code, out = sc("eye", "--cursors", "0.5,0.3,0.3")
        self.assertIn("EYE CLOSED", out)


class TestCtle(unittest.TestCase):
    def test_design_roundtrip(self):
        code, out = sc("ctle", "--design", "--fnyq", "12.5G", "--peaking-db", "10", "--dc-gain-db", "-6", "--cl", "50f")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"DC gain = .*= (-?[\d.]+) dB", out), -6.0, delta=0.01)
        self.assertAlmostEqual(grab(r"ideal peaking = .*= ([\d.]+) dB", out), 10.0, delta=0.01)
        self.assertAlmostEqual(grab(r"pole fp1 = .*?\s+([\d.]+) GHz", out), 12.5, delta=0.01)
        self.assertAlmostEqual(grab(r"pole fp2 = .*?\s+([\d.]+) GHz", out), 18.75, delta=0.01)
        actual = grab(r"-> peaking ([\d.]+) dB", out)
        self.assertTrue(4.0 < actual < 10.0, out)  # real peaking is below the ideal value

    def test_evaluate_formulas(self):
        # gm 10 mS, RS 400 -> 1+gm*RS/2 = 3 (9.54 dB); RD 100 -> DC gain 1/3 (-9.54 dB)... gm*RD = 1
        code, out = sc("ctle", "--gm", "10m", "--rs", "400", "--cs", "100f", "--rd", "100", "--cl", "50f", "--fnyq", "12.5G")
        self.assertAlmostEqual(grab(r"ideal peaking = .*= ([\d.]+) dB", out), 9.542, delta=0.01)
        self.assertAlmostEqual(grab(r"zero fz = .*?\s+([\d.]+) GHz", out), 1 / (2 * math.pi * 400 * 100e-15) / 1e9, delta=0.01)


class TestPassiveAndTx(unittest.TestCase):
    def test_tcoil_mfed(self):
        code, out = sc("tcoil", "--c", "300f", "--r", "50", "--f", "14G")
        self.assertAlmostEqual(grab(r"L1 = L2 = .*?\s+([\d.]+) pH", out), 250.0, delta=0.5)   # C*R^2/3
        self.assertAlmostEqual(grab(r"coupling k = .*?\s+([\d.]+)", out), 0.5, delta=0.002)
        self.assertAlmostEqual(grab(r"bridge capacitor CB = .*?\s+([\d.]+) fF", out), 25.0, delta=0.1)  # C/12
        self.assertAlmostEqual(grab(r"\(([\d.]+) x\)", out), 2.72 / 2, delta=0.01)
        x = 2 * math.pi * 14e9 * 300e-15 * 50
        self.assertAlmostEqual(grab(r"return loss .*?\s+(-[\d.]+) dB", out), 20 * math.log10(x / math.sqrt(4 + x * x)), delta=0.1)

    def test_tcoil_butterworth(self):
        code, out = sc("tcoil", "--c", "300f", "--zeta", "0.7071")
        self.assertAlmostEqual(grab(r"coupling k = .*?\s+([\d.]+)", out), 1 / 3, delta=0.002)
        self.assertAlmostEqual(grab(r"\(([\d.]+) x\)", out), 2.83 / 2, delta=0.01)

    def test_txdrv(self):
        code, out = sc("txdrv", "--type", "sst", "--vppd", "1", "--taps", "-0.1,0.7,-0.2", "--slices", "50", "--cpad", "300f", "--baud", "25G")
        self.assertIn("5 mA", out)
        self.assertAlmostEqual(grab(r"FFE boost = .*?\s+([\d.]+) dB", out), 7.96, delta=0.01)
        self.assertIn("5, 35, 10", out)
        code, out = sc("txdrv", "--type", "cml", "--vppd", "1", "--vdd", "1.2")
        self.assertIn("20 mA", out)

    def test_sevref_pod(self):
        code, out = sc("sevref", "--vddq", "1.2", "--ron", "34", "--rtt", "60")
        self.assertAlmostEqual(grab(r"optimum Vref \(mid-swing\)\s+([\d.]+) V", out), 1.2 * (2 * 34 + 60) / (2 * 94), delta=0.001)
        self.assertIn("NMOS input pair", out)
        code, out = sc("sevref", "--vddq", "0.5", "--ron", "40", "--rtt", "40", "--term", "vss")
        self.assertAlmostEqual(grab(r"optimum Vref \(mid-swing\)\s+([\d.]+) V", out), 0.125, delta=0.001)
        self.assertIn("PMOS input pair", out)


class TestLoops(unittest.TestCase):
    def test_pll_design_roundtrip(self):
        code, out = sc("pll", "--design", "--fc", "1M", "--pm", "60", "--kvco", "1G", "--icp", "100u", "--n", "64", "--fref", "156.25M")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"unity-gain bandwidth fc\s+([\d.]+) MHz", out), 1.0, delta=0.005)
        self.assertAlmostEqual(grab(r"phase margin\s+([\d.]+) deg", out), 60.0, delta=0.1)
        # gamma = tan60 + sec60 = 3.732 -> C1/C2 = gamma^2 - 1 = 12.93
        self.assertAlmostEqual(grab(r"C1/C2 = ([\d.]+)", out), 12.93, delta=0.05)
        self.assertIn("OK", out)

    def test_cdr_formulas_and_dither(self):
        code, out = sc("cdr", "--kp", "0.004", "--ki", "0.00001", "--baud", "25G", "--decim", "8", "--latency", "3", "--sigma-ui", "0.02")
        kpd = 2 * 0.5 / (math.sqrt(2 * math.pi) * 0.02)
        fc = 0.004 * kpd * 25e9 / (2 * math.pi)
        self.assertAlmostEqual(grab(r"loop bandwidth .*?\s+([\d.]+) MHz", out), fc / 1e6, delta=0.5)
        self.assertAlmostEqual(grab(r"zeta = ([\d.]+)", out), 0.004 / 2 * math.sqrt(kpd * 8 / 1e-5), delta=0.02)
        # limit cycle of e[n+1] = e[n] - step*sign(e[n-D]) is (1+2D)*step peak-to-peak
        for d in (0, 1, 3):
            e, hist = 0.3, [0.3] * (d + 1)
            trace = []
            for _ in range(400):
                e -= 1.0 * (1 if hist[-(d + 1)] > 0 else -1)
                hist.append(e)
                trace.append(e)
            self.assertAlmostEqual(max(trace[100:]) - min(trace[100:]), 1 + 2 * d, places=6)
        self.assertAlmostEqual(grab(r"dither .*?\s+([\d.]+) UI pp", out), 7 * 0.004 * 8, delta=1e-4)


class TestLinearity(unittest.TestCase):
    def test_tanh(self):
        vs, g = 0.2, 2.0
        rows = [[x / 1000, g * vs * math.tanh(x / 1000 / vs)] for x in range(-600, 601, 5)]
        code, out = sc("lin", write_csv(rows, ["vin", "vout"]), "--amp", "0.04")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"small-signal gain at 0\s+([\d.]+)", out), 2.0, delta=0.01)
        # tanh(u)/u = 10^(-1/20) -> u = 0.6013
        lo, hi = 0.1, 2.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if math.tanh(mid) / mid > 10 ** (-1 / 20) else (lo, mid)
        self.assertAlmostEqual(grab(r"1 dB compression input\s+([\d.]+) mV", out), lo * vs * 1e3, delta=1.0)
        # HD3 ~ (A/Vs)^2/12 for small A: (0.2)^2/12 = 0.00333 -> -49.5 dBc
        self.assertAlmostEqual(grab(r"HD2, HD3\s+-?[\d.]+ dBc, (-[\d.]+) dBc", out), -49.5, delta=0.6)

    def test_rlm(self):
        code, out = sc("rlm", "--levels", "-3", "-1", "1", "3")
        self.assertAlmostEqual(grab(r"RLM\s+([\d.]+)", out), 1.0, delta=1e-4)
        code, out = sc("rlm", "--levels", "-3,-0.9,1,3")
        self.assertAlmostEqual(grab(r"RLM\s+([\d.]+)", out), 0.9, delta=1e-4)
        self.assertIn("FAIL", out)


if __name__ == "__main__":
    unittest.main()
