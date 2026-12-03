"""Offline tests for analog-design-methodology scripts. Run:  python -m unittest discover -s dev/tests"""
import cmath
import csv
import json
import math
import os
import re
import subprocess
import sys
import unittest

import tempfiles

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "analog-design-methodology", "scripts"))
sys.path.insert(0, SCRIPTS)
import analog_calc as ac  # noqa: E402

# Child processes always write UTF-8 and the parent always decodes UTF-8, whatever the console code page
# (UTF-8 or a legacy ANSI/DBCS page) or PYTHONIOENCODING/PYTHONUTF8 of the terminal that runs the tests.
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))


def run(script, *args):
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *map(str, args)],
                       capture_output=True, **UTF8)
    return p.returncode, p.stdout + p.stderr


def grab(pattern, text):
    m = re.search(pattern, text)
    assert m, f"pattern {pattern!r} not found in:\n{text}"
    return float(m.group(1))


def write_csv(rows, header):
    fd, path = tempfiles.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


def logspace(a, b, n):
    return [10 ** (math.log10(a) + i * (math.log10(b) - math.log10(a)) / (n - 1)) for i in range(n)]


class TestNum(unittest.TestCase):
    def test_parse(self):
        self.assertAlmostEqual(ac.num("10p"), 1e-11)
        self.assertAlmostEqual(ac.num("2.5MHz"), 2.5e6)
        self.assertAlmostEqual(ac.num("1meg"), 1e6)
        self.assertAlmostEqual(ac.num("1e-12"), 1e-12)
        self.assertAlmostEqual(ac.num("1.2V"), 1.2)
        self.assertAlmostEqual(ac.num("40"), 40)
        self.assertAlmostEqual(ac.num("100u"), 1e-4)


class TestGmid(unittest.TestCase):
    def test_roundtrip_and_ic1(self):
        g = ac.ic_to_gmid(1.0, 1.3, 27)
        self.assertAlmostEqual(g, (2 / (1 + math.sqrt(5))) / (1.3 * ac.ut(27)), places=6)
        for gm_id in (5, 10, 15, 20, 25):
            self.assertAlmostEqual(ac.ic_to_gmid(ac.gmid_to_ic(gm_id, 1.3, 27), 1.3, 27), gm_id, places=6)

    def test_reject_above_limit(self):
        with self.assertRaises(ValueError):
            ac.gmid_to_ic(40, 1.3, 27)

    def test_width(self):
        code, out = run("analog_calc.py", "gmid", "--ic", "2", "--ispec-sq", "1u", "--id", "10u", "--l", "1u")
        self.assertEqual(code, 0, out)
        # W = ID*L/(Ispec*IC) = 10u*1u/(1u*2) = 5 um
        self.assertIn("5 um", out)


class TestLut(unittest.TestCase):
    def test_lookup_and_refuse_extrapolation(self):
        rows = [[0.1, g, 100 / g, 10 + g] for g in (5, 10, 15, 20)] + [[0.5, g, 20 / g, 40 + g] for g in (5, 10, 15, 20)]
        path = write_csv(rows, ["L", "gm_id", "id_w", "gm_gds"])
        code, out = run("analog_calc.py", "lut", "--table", path, "--l", "0.5", "--gm-id", "12.5", "--gm", "1m")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"gm_gds\s+([\d.]+)", out), 52.5, places=2)
        code, out = run("analog_calc.py", "lut", "--table", path, "--l", "0.3", "--gm-id", "10")
        self.assertNotEqual(code, 0)
        self.assertIn("not in LUT", out)
        code, out = run("analog_calc.py", "lut", "--table", path, "--l", "0.5", "--gm-id", "25")
        self.assertNotEqual(code, 0)


class TestSizing(unittest.TestCase):
    def test_miller_textbook_pm(self):
        code, out = run("analog_calc.py", "miller", "--gbw", "10M", "--cl", "10p", "--gbw-margin", "1")
        self.assertEqual(code, 0, out)
        self.assertAlmostEqual(grab(r"PM est. \(RHP zero kept\)\s+([\d.]+)", out), 59.85, delta=0.2)
        self.assertAlmostEqual(grab(r"p2 = .*= ([\d.]+) x GBW", out), 2.2, delta=0.01)

    def test_ota5t(self):
        code, out = run("analog_calc.py", "ota5t", "--gbw", "50M", "--cl", "1p", "--gbw-margin", "1",
                        "--gmid-in", "15", "--gmid-load", "8", "--gmgds-in", "30", "--gmgds-load", "30")
        self.assertEqual(code, 0, out)
        # gm1 = 2*pi*50M*1p = 314.2 uS; ID = 20.94 uA; Itail = 41.9 uA
        self.assertIn("314.2 uS", out)
        self.assertIn("41.89 uA", out)
        # A0 = 15/(15/30+8/30) = 19.565
        self.assertAlmostEqual(grab(r"A0 = gm1/\(gds2\+gds4\)\s+([\d.]+)", out), 19.565, delta=0.05)


class TestStability(unittest.TestCase):
    def one_pole(self, invert):
        rows = []
        for f in logspace(10, 1e6, 400):
            L = 10 / (1 + 1j * f / 1e3)
            if invert:
                L = -L
            rows.append([f, 20 * math.log10(abs(L)), math.degrees(cmath.phase(L))])
        return write_csv(rows, ["freq", "mag_db", "phase_deg"])

    def test_one_pole_both_conventions(self):
        for inv in (False, True):
            code, out = run("analog_calc.py", "pm", self.one_pole(inv))
            self.assertEqual(code, 0, out)
            self.assertAlmostEqual(grab(r"PM = ([\d.]+) deg", out), 95.74, delta=0.1)
            self.assertAlmostEqual(grab(r"f = ([\d.]+) kHz", out), 9.95, delta=0.02)

    def test_three_pole_gain_margin(self):
        # L = 100/(1+s/p)^3, p = 1 kHz: phase -180 at f = p*tan(60deg) = 1.732 kHz, |L| = 100/8 -> GM = -21.9 dB (unstable)
        rows = []
        for f in logspace(1, 1e6, 2000):
            L = 100 / (1 + 1j * f / 1e3) ** 3
            rows.append([f, 20 * math.log10(abs(L)), math.degrees(cmath.phase(L))])
        code, out = run("analog_calc.py", "pm", write_csv(rows, ["freq", "mag_db", "phase_deg"]))
        self.assertAlmostEqual(grab(r"GM = (-?[\d.]+) dB", out), -21.94, delta=0.1)
        self.assertIn("FAIL", out)

    def test_no_crossing(self):
        rows = [[f, -20.0, -10.0] for f in logspace(1, 1e3, 20)]
        code, out = run("analog_calc.py", "pm", write_csv(rows, ["freq", "mag_db", "phase_deg"]))
        self.assertIn("NOT ESTABLISHED", out)


class TestNoiseEtc(unittest.TestCase):
    def test_noise_flat(self):
        f = logspace(1, 1e6, 200)
        code, out = run("analog_calc.py", "noise", write_csv([[x, 10e-9] for x in f], ["freq", "vn"]))
        self.assertIn("10 uV", out)

    def test_jitter_flat(self):
        f = logspace(1, 1e6, 300)
        code, out = run("analog_calc.py", "jitter", write_csv([[x, -100] for x in f], ["freq", "l_dbc"]), "--fc", "1G")
        self.assertAlmostEqual(grab(r"RMS jitter\s+([\d.]+) ps", out), 2.25, delta=0.01)

    def test_ktc(self):
        code, out = run("analog_calc.py", "ktc", "--c", "1p")
        self.assertAlmostEqual(grab(r"vn_rms\s+([\d.]+) uV", out), 64.4, delta=0.2)

    def test_tc_and_enob_and_pelgrom(self):
        code, out = run("analog_calc.py", "tc", "--vmax", "1.2010", "--vmin", "1.1990", "--vnom", "1.2", "--tmin", "-40", "--tmax", "125")
        self.assertAlmostEqual(grab(r"TC\s+([\d.]+) ppm", out), 10.10, delta=0.01)
        code, out = run("analog_calc.py", "enob", "--sinad", "62")
        self.assertAlmostEqual(grab(r"ENOB\s+([\d.]+)", out), 10.01, delta=0.01)
        code, out = run("analog_calc.py", "pelgrom", "--avt", "3", "--w", "4", "--l", "1")
        self.assertAlmostEqual(grab(r"sigma\(dVT\)\s+([\d.]+) mV", out), 1.5, delta=0.001)


class TestSpecCheck(unittest.TestCase):
    def spec(self):
        s = {"cell": "t", "conditions": ["tt", "ss"], "default_target_margin": 0.1, "overdesign_factor": 3,
             "metrics": [{"name": "A0", "unit": "dB", "min": 40, "target_margin_abs": 3},
                         {"name": "GBW", "unit": "Hz", "min": 50e6},
                         {"name": "Idd", "unit": "A", "max": 50e-6},
                         {"name": "Area", "unit": "um2", "objective": "minimize"}]}
        fd, path = tempfiles.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(s, fh)
        return path

    def res(self, d):
        rows = [[m, c, v] for m, cv in d.items() for c, v in cv.items()]
        return write_csv(rows, ["metric", "condition", "value"])

    def test_check_statuses(self):
        r = self.res({"A0": {"tt": 45, "ss": 41}, "GBW": {"tt": 200e6, "ss": 180e6},
                      "Idd": {"tt": 30e-6, "ss": "INVALID"}, "Area": {"tt": 100, "ss": 100}})
        code, out = run("spec_check.py", "check", "--spec", self.spec(), r)
        self.assertIn("| A0 | ss | 41 | 1 | PASS | THIN |", out)
        self.assertIn("OVER-designed: GBW", out)
        self.assertIn("INCOMPLETE", out)
        self.assertNotEqual(code, 0)

    def test_missing_condition_is_not_run(self):
        r = self.res({"A0": {"tt": 50}, "GBW": {"tt": 60e6}, "Idd": {"tt": 30e-6}, "Area": {"tt": 1}})
        code, out = run("spec_check.py", "check", "--spec", self.spec(), r)
        self.assertIn("NOT RUN", out)
        self.assertIn("INCOMPLETE", out)

    def test_compare_pareto(self):
        base = {"A0": {"tt": 46, "ss": 45}, "GBW": {"tt": 60e6, "ss": 58e6}}
        a = self.res({**base, "Idd": {"tt": 40e-6, "ss": 42e-6}, "Area": {"tt": 100, "ss": 100}})
        b = self.res({**base, "Idd": {"tt": 30e-6, "ss": 32e-6}, "Area": {"tt": 100, "ss": 100}})
        c = self.res({**base, "Idd": {"tt": 20e-6, "ss": 22e-6}, "Area": {"tt": 300, "ss": 300}})
        d = self.res({"A0": {"tt": 38, "ss": 37}, "GBW": {"tt": 60e6, "ss": 58e6},
                      "Idd": {"tt": 10e-6, "ss": 11e-6}, "Area": {"tt": 50, "ss": 50}})
        code, out = run("spec_check.py", "compare", "--spec", self.spec(), a, b, c, d, "--names", "A", "B", "C", "D")
        self.assertEqual(code, 0, out)
        self.assertIn("Feasible (all limits PASS at all conditions): A, B, C", out)
        self.assertIn("A is dominated by B", out)
        self.assertIn("Pareto survivors: B, C", out)


if __name__ == "__main__":
    unittest.main()
