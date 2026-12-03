import math
import unittest

from test_scripts import grab, run, write_csv


class TestStep(unittest.TestCase):
    def test_first_order(self):
        tau, ts = 1e-6, 1e-6
        rows = []
        for i in range(4001):
            t = i * 5e-9
            v = 0.2 if t < ts else 0.2 + 1.0 * (1 - math.exp(-(t - ts) / tau))
            rows.append([t, v])
        code, out = run("analog_calc.py", "step", write_csv(rows, ["time", "v"]), "--t-step", "1u", "--tail-frac", "0.01")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"10-90% rise/fall time\s+([\d.]+) us", out), math.log(9), delta=0.02)
        self.assertAlmostEqual(grab(r"settling time to .*?\s+([\d.]+) us", out), math.log(100), delta=0.05)
        self.assertIn("overshoot                    0.00 %", out)

    def test_ramp_and_not_settled(self):
        rows = [[i * 1e-8, min(1.0, i * 1e-8 / 1e-6)] for i in range(301)]  # 1 V/us ramp, flat after 1 us
        code, out = run("analog_calc.py", "step", write_csv(rows, ["time", "v"]))
        self.assertAlmostEqual(grab(r"average slope \(20-80%\)\s+([\d.]+) V/us", out), 1.0, delta=0.01)
        rows = [[i * 1e-8, i * 1e-8 / 1e-6] for i in range(101)]  # never flattens
        code, out = run("analog_calc.py", "step", write_csv(rows, ["time", "v"]), "--tail-frac", "0.01")
        self.assertIn("NOT SETTLED", out)


if __name__ == "__main__":
    unittest.main()
