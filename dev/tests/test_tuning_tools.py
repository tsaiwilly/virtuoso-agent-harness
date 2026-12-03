"""Offline tests: sensitivity matrix, DNL/INL, track-and-hold budget."""
import json
import math
import os
import unittest

import tempfiles
from test_scripts import grab, run, write_csv


def spec_file():
    s = {"cell": "ota", "conditions": ["tt"], "default_target_margin": 0.1,
         "metrics": [{"name": "GBW", "unit": "Hz", "min": 50e6},
                     {"name": "PM", "unit": "deg", "min": 60, "target_margin_abs": 5},
                     {"name": "A0", "unit": "dB", "min": 30, "target_margin_abs": 2},
                     {"name": "Idd", "unit": "uA", "max": 80, "objective": "minimize"}]}
    fd, path = tempfiles.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(s, fh)
    return path


def res(d):
    return write_csv([[m, "tt", v] for m, v in d.items()], ["metric", "condition", "value"])


class TestSens(unittest.TestCase):
    def test_picks_knob_without_breaking_others(self):
        base = res({"GBW": 45e6, "PM": 70, "A0": 33, "Idd": 60})          # GBW fails (needs 55e6 for 10 % margin)
        itail = res({"GBW": 50e6, "PM": 69, "A0": 33, "Idd": 72})         # +5 MHz per step, costs current
        w1 = res({"GBW": 49e6, "PM": 64, "A0": 33.2, "Idd": 60})          # +4 MHz per step but PM -6 per step
        l4 = res({"GBW": 44.5e6, "PM": 66, "A0": 35, "Idd": 60})          # wrong direction, weak
        code, out = run("spec_check.py", "sens", "--spec", spec_file(), "--base", base,
                        "--pert", f"Itail+20%={itail}", "--pert", f"W1+20%={w1}", "--pert", f"L4+50%={l4}")
        self.assertEqual(code, 0, out)
        self.assertIn("Which knob fixes GBW", out)
        # Itail: needs (55-45)/5 = 2.0 steps; W1: 2.5 steps -> PM 70-15 = 55 -> FAIL
        self.assertIn("| Itail+20% | 2.00 x, same direction |", out)
        self.assertIn("would FAIL: PM", out)
        self.assertIn("Suggested next change: **Itail+20%**", out)
        self.assertIn("OPPOSITE direction", out)     # L4 moves GBW the wrong way
        self.assertIn("weak knob", out)

    def test_right_sizing_branch(self):
        base = res({"GBW": 80e6, "PM": 75, "A0": 36, "Idd": 60})
        itail = res({"GBW": 90e6, "PM": 74, "A0": 36, "Idd": 72})
        code, out = run("spec_check.py", "sens", "--spec", spec_file(), "--base", base, "--pert", f"Itail+20%={itail}")
        self.assertIn("right-sizing", out)
        self.assertIn("| Idd | Itail+20% (opposite direction) | -20.0% | none |", out)


class TestDnl(unittest.TestCase):
    def test_dac_endpoint(self):
        vals = [0, 1, 2, 3.5, 4, 5, 6, 7]            # code 3 is 0.5 LSB high
        code, out = run("analog_calc.py", "dnl", write_csv([[i, v] for i, v in enumerate(vals)], ["code", "value"]))
        self.assertAlmostEqual(grab(r"max \|DNL\|\s+([\d.]+)", out), 0.5, delta=1e-3)
        self.assertAlmostEqual(grab(r"max \|INL\|\s+([\d.]+)", out), 0.5, delta=1e-3)
        self.assertIn("monotonic                    yes", out)

    def test_non_monotonic(self):
        vals = [0, 1, 2, 1.8, 4, 5]
        code, out = run("analog_calc.py", "dnl", write_csv([[i, v] for i, v in enumerate(vals)], ["code", "value"]))
        self.assertIn("NO:", out)
        self.assertIn("FAIL", out)

    def test_pi_full_circle_wrap(self):
        # 16-code PI over a 100 ps period; delays wrap; code 5 is 1 ps late (LSB 6.25 ps)
        period, n = 100e-12, 16
        rows = []
        for i in range(n):
            d = (30e-12 + i * period / n + (1e-12 if i == 5 else 0)) % period
            rows.append([i, d])
        code, out = run("analog_calc.py", "dnl", write_csv(rows, ["code", "value"]),
                        "--wrap", "100p", "--full-circle", "--increasing", "--unit", "s")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"LSB \(average step\)\s+([\d.]+) ps", out), 6.25, delta=0.01)
        self.assertAlmostEqual(grab(r"max \|DNL\|\s+([\d.]+)", out), 1 / 6.25, delta=1e-3)
        self.assertIn("monotonic                    yes", out)
        self.assertIn("PASS", out)

    def test_theory_linear_weight_pi(self):
        # sinusoidal I/Q mixed with linear weights: phase = atan(w/(1-w)); INL peaks near 4.1 deg of a 90 deg quadrant
        n = 64
        rows = [[i, math.degrees(math.atan2(i / n, 1 - i / n))] for i in range(n + 1)]
        code, out = run("analog_calc.py", "dnl", write_csv(rows, ["code", "value"]), "--unit", "deg")
        lsb = 90 / n
        self.assertAlmostEqual(grab(r"max \|INL\|\s+([\d.]+) LSB", out) * lsb, 4.07, delta=0.1)


class TestSh(unittest.TestCase):
    def test_budget(self):
        code, out = run("analog_calc.py", "sh", "--bits", "8", "--fs", "1G", "--cs", "50f", "--vfs", "0.8",
                        "--fin", "500M", "--jitter", "200f", "--differential")
        self.assertEqual(code, 0, out)
        tau = 400e-12 / (9 * math.log(2))
        self.assertAlmostEqual(grab(r"tau <= ([\d.]+) ps", out), tau * 1e12, delta=0.05)
        self.assertAlmostEqual(grab(r"total R allowed .*?\s+([\d.]+) kOhm", out), tau / 50e-15 / 1e3, delta=0.005)
        self.assertAlmostEqual(grab(r"jitter SNR .*?\s+([\d.]+) dB", out), -20 * math.log10(2 * math.pi * 500e6 * 200e-15), delta=0.05)
        vn = math.sqrt(2 * 1.380649e-23 * 300.15 / 50e-15)
        self.assertAlmostEqual(grab(r"kT/C noise .*?\s+([\d.]+) uV", out), vn * 1e6, delta=0.5)


if __name__ == "__main__":
    unittest.main()
