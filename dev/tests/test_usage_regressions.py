"""Regression tests for tool behaviour. Synthetic data only: no PDK content.

Covers: gm/ID table builder, 5T OTA sizing from tables with the headroom check, netlists whose design
variables have no value, replacing a model include, operating-point table input forms, dcmatch results,
revision names, CDF value comparison, Maestro setup guards and the point-log reader.
"""
import csv
import json
import math
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import tempfiles

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "virtuoso-design-sim", "scripts"))
ANA = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "analog-design-methodology", "scripts"))
sys.path.insert(0, SIM)
sys.path.insert(0, ANA)
import gmid_lut  # noqa: E402
import netlist_tool as nt  # noqa: E402
import results_to_csv as rtc  # noqa: E402
import run_variants as rv  # noqa: E402
import vb_helpers as vb  # noqa: E402

UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))


def run(script, *args, folder=SIM):
    p = subprocess.run([sys.executable, os.path.join(folder, script), *map(str, args)], capture_output=True, **UTF8)
    return p.returncode, p.stdout + p.stderr


def tmpdir():
    return tempfiles.mkdtemp(prefix="skill run 測試 ")          # space and non-ASCII on purpose


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


# ---------------------------------------------------------------- gm/ID table

W_REF, FREQ, N_UT, VTH, CGG, LAMBDA = 2e-6, 1e6, 0.035, 0.35, 2e-15, 0.02


def device(vgs, l):
    """Smooth weak-to-strong inversion model with known gm/ID: id = I0*ln(1+exp(x))^2, x = (vgs-vth)/(2*n*UT)."""
    x = (vgs - VTH) / (2 * N_UT)
    soft = math.log1p(math.exp(x))
    i0 = 4e-6 * 100e-9 / l
    i_d = i0 * soft ** 2
    gm = i0 * 2 * soft * (math.exp(x) / (1 + math.exp(x))) / (2 * N_UT)
    return i_d, gm, LAMBDA * i_d * 100e-9 / l


def psf(kind, rows):
    body = "\n".join(f'"vgs" {v:.6e}\n' + "\n".join(f'"{k}" {val}' for k, val in sig.items()) for v, sig in rows)
    return f'HEADER\n"PSFversion" "1.00"\n"analysis type" "{kind}"\nTYPE\nSWEEP\n"vgs" "sweep"\nTRACE\nVALUE\n{body}\nEND\n'


def fake_results(root, plan):
    for entry in plan["files"]:
        raw = os.path.join(root, "runs", entry["raw"][:-4], entry["raw"])
        dc, ag, ad = [], [], []
        for k in range(101):
            vgs = k * 0.01
            i_d, gm, gds = device(vgs, entry["l"])
            dc.append((vgs, {"VD:p": f"{-i_d:.9e}", "M0:vdsat": f"{0.05 + 0.2 * vgs:.6e}"}))
            ag.append((vgs, {"VD:p": f"({-gm:.9e} 1.0e-12)", "VG:p": f"(-1.0e-13 {-2 * math.pi * FREQ * CGG:.9e})"}))
            ad.append((vgs, {"VD:p": f"({-gds:.9e} 2.0e-12)", "VG:p": "(0.0 0.0)"}))
        write(os.path.join(raw, "dcVgs.dc"), psf("dc", dc))
        write(os.path.join(raw, "acG.ac"), psf("ac", ag))
        write(os.path.join(raw, "acD.ac"), psf("ac", ad))
        for k, v in enumerate(plan.get("vds_extra") or []):          # same gm, gds rises as |VDS| falls
            low = [(vgs, {"VD:p": f"({-device(vgs, entry['l'])[2] * plan['vds'] / v:.9e} 2.0e-12)", "VG:p": "(0.0 0.0)"})
                   for vgs, _ in ad]
            write(os.path.join(raw, f"acG{k}.ac"), psf("ac", ag))
            write(os.path.join(raw, f"acD{k}.ac"), psf("ac", low))


class TestGmidLut(unittest.TestCase):
    def build(self, kind="n"):
        d = tmpdir()
        out = os.path.join(d, "lut", kind)
        code, text = run("gmid_lut.py", "netlist", "--include", "/pdk/models.scs", "--section", "corner_tt", "--model", f"{kind}mos_core",
                         "--type", kind, "--vdd", "1.0", "--wref", "2u", "--inst-params", "nf=4", "--lengths", "100n,200n",
                         "--out-dir", out, folder=ANA)
        self.assertEqual(code, 0, text)
        plan = json.loads(read(os.path.join(out, "plan.json")))
        fake_results(d, plan)
        lut = os.path.join(d, f"{kind}_lut.csv")
        code, text = run("gmid_lut.py", "build", "--plan", os.path.join(out, "plan.json"), "--raw-root", os.path.join(d, "runs"),
                         "--out", lut, folder=ANA)
        self.assertEqual(code, 0, text)
        return d, out, lut, text

    def test_netlist_text(self):
        d, out, _, _ = self.build("p")
        text = read(os.path.join(out, "pmos_L100n.scs"))
        self.assertIn('include "/pdk/models.scs" section=corner_tt', text)
        self.assertIn("M0 (d g 0 0) pmos_core l=100n w=2u nf=4", text)
        self.assertIn("VG (g 0) vsource dc=-vgs mag=acg", text)          # p-type: negative gate and drain
        self.assertIn("save VD:p VG:p M0:vdsat", text)
        for stmt in ("dcVgs dc param=vgs", "acG ac freq=", "altD alter param=acd value=1", "acD ac freq="):
            self.assertIn(stmt, text)

    def test_table_matches_the_model(self):
        _, _, lut, text = self.build()
        self.assertIn("2 lengths", text)
        self.assertNotIn("WARNING", text)
        with open(lut, encoding="utf-8") as fh:
            rows = list(csv.DictReader(ln for ln in fh if not ln.startswith("#")))
        self.assertEqual(sorted({r["L"] for r in rows}), ["0.1", "0.2"])
        r = min((r for r in rows if r["L"] == "0.1"), key=lambda r: abs(float(r["vgs"]) - 0.5))
        i_d, gm, gds = device(0.5, 100e-9)
        self.assertAlmostEqual(float(r["gm_id"]), gm / i_d, delta=1e-3 * gm / i_d)
        self.assertAlmostEqual(float(r["id_w"]), i_d / 2.0, delta=1e-3 * i_d)        # A per um, W = 2 um
        self.assertAlmostEqual(float(r["gm_gds"]), gm / gds, delta=1e-3 * gm / gds)
        self.assertAlmostEqual(float(r["ft"]), gm / (2 * math.pi * CGG), delta=1e-3 * gm / CGG)
        self.assertAlmostEqual(float(r["gm_gds@0.1"]), gm / gds / 5, delta=1e-3 * gm / gds)    # |VDS| 0.5 -> 0.1: 5x the gds
        self.assertEqual(float(r["vds"]), 0.5)
        g = [float(x["gm_id"]) for x in rows if x["L"] == "0.1"]
        self.assertEqual(g, sorted(g, reverse=True), "gm/ID must fall monotonically so the lookup is unique")

    def test_lookup_and_ota_from_tables(self):
        _, _, lut, _ = self.build()
        code, out = run("analog_calc.py", "lut", "--table", lut, "--l", "0.2", "--gm-id", "15", "--gm", "400u", folder=ANA)
        self.assertEqual(code, 0, out)
        code, out = run("gmid_lut.py", "show", lut, "--gm-id", "15", folder=ANA)
        self.assertEqual(code, 0, out)
        base = ["ota5t", "--gbw", "100M", "--cl", "1p", "--vdd", "1.0", "--lut-in", f"{lut}:0.2", "--lut-load", f"{lut}:0.2",
                "--lut-tail", f"{lut}:0.2"]
        code, out = run("analog_calc.py", *base, "--gmid-in", "15", "--gmid-load", "6", "--gmid-tail", "6", "--vcm", "0.5",
                        folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertIn("SHORT", out)
        self.assertIn("Do not simulate this sizing", out)
        code, out = run("analog_calc.py", *base, "--gmid-in", "20", "--gmid-load", "16", "--gmid-tail", "18", "--vcm", "0.6",
                        folder=ANA)
        self.assertEqual(code, 0, out)
        self.assertNotIn("SHORT", out)
        self.assertIn("A0 from the LUT", out)
        self.assertIn("input CM range", out)

    def test_missing_result_is_an_error(self):
        d, out, _, _ = self.build()
        code, text = run("gmid_lut.py", "build", "--plan", os.path.join(out, "plan.json"), "--raw-root", out, "--out",
                         os.path.join(d, "x.csv"), folder=ANA)
        self.assertNotEqual(code, 0)
        self.assertIn("not found", text)

    def test_reader_accepts_real_and_complex_values(self):
        d = tmpdir()
        path = write(os.path.join(d, "a.ac"), psf("ac", [(0.1, {"VD:p": "(-1.5e-06 2.0e-09)", "X": "3.0e-03"})]))
        data = gmid_lut.read_sweep(path)
        self.assertEqual(data["VD:p"][0], complex(-1.5e-06, 2.0e-09))
        self.assertEqual(data["X"][0], complex(3.0e-03, 0))


# ---------------------------------------------------------------- netlist tool

EXPORT = '''simulator lang=spectre
global 0
parameters L1 WF1 VDD CL
include "/pdk/models.scs" section=corner_tt
subckt amp IN OUT VDD VSS
parameters gain=2 trim
    M1 (OUT IN VSS VSS) nmos_core l=L1 w=WF1*4 nf=4
ends amp
XDUT (VIN VOUT VDD 0) amp
simulatorOptions options temp=27 tnom=27
saveOptions options save=allpub
'''


class TestNetlistDesignVariables(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.src = write(os.path.join(self.d, "input.scs"), EXPORT)
        self.vars = write(os.path.join(self.d, "base_vars.json"), json.dumps({"L1": "180n", "WF1": "480n", "VDD": "1.0", "CL": "1p"}))

    def test_info_reports_variables_without_a_value(self):
        code, out = run("netlist_tool.py", "info", self.src)
        self.assertEqual(code, 0, out)
        self.assertIn("parameters WITHOUT a value: L1, WF1, VDD, CL", out)
        self.assertNotIn("trim", out.split("WITHOUT")[1].splitlines()[0])       # subcircuit parameters are not listed

    def test_params_file_and_override(self):
        out_file = os.path.join(self.d, "run", "tb.scs")
        code, out = run("netlist_tool.py", "edit", self.src, "--out", out_file, "--params-file", self.vars, "--param", "VDD=0.9")
        self.assertEqual(code, 0, out)
        text = read(out_file)
        self.assertIn("parameters L1=180n WF1=480n VDD=0.9 CL=1p", text)
        self.assertIn("parameters gain=2 trim", text)                             # the subcircuit line is untouched
        self.assertIn("l=L1 w=WF1*4", text)
        self.assertNotIn("WITHOUT a value", out)

    def test_left_over_variable_is_an_error(self):
        code, out = run("netlist_tool.py", "edit", self.src, "--out", os.path.join(self.d, "x.scs"), "--param", "VDD=1.0")
        self.assertEqual(code, 1, out)
        self.assertIn("still without a value: L1, WF1, CL", out)

    def test_replace_wrapper_include(self):
        out_file = os.path.join(self.d, "mm.scs")
        code, out = run("netlist_tool.py", "edit", self.src, "--out", out_file, "--params-file", self.vars,
                        "--drop-include", "models.scs", "--add-include", "/pdk/mos.scs section=mismatch")
        self.assertEqual(code, 0, out)
        text = read(out_file)
        self.assertNotIn("models.scs", text)
        self.assertIn('include "/pdk/mos.scs" section=mismatch', text)
        self.assertLess(text.index("mos.scs"), text.index("subckt amp"))

    def test_include_forms_and_missing_target(self):
        for given in ('include "/a/b.scs" section=tt', "include /a/b.scs section=tt", "/a/b.scs section=tt"):
            self.assertEqual(nt.normalize_include(given), 'include "/a/b.scs" section=tt')
        self.assertEqual(nt.normalize_include("/a/b.scs"), 'include "/a/b.scs"')
        code, out = run("netlist_tool.py", "edit", self.src, "--out", os.path.join(self.d, "y.scs"), "--params-file", self.vars,
                        "--drop-include", "no_such_file")
        self.assertEqual(code, 1, out)
        self.assertIn("model includes were NOT changed", out)

    def test_corner_matrix_can_replace_the_include(self):
        matrix = write(os.path.join(self.d, "corners.json"), json.dumps({
            "ss_125": {"drop_include": "models.scs", "add_include": ["/pdk/mos.scs section=mos_ss"], "temp": 125,
                       "params": {"VDD": "0.9", "L1": "180n", "WF1": "480n", "CL": "1p"}}}))
        code, out = run("netlist_tool.py", "corners", self.src, "--matrix", matrix, "--out-dir", os.path.join(self.d, "c"))
        self.assertEqual(code, 0, out)
        text = read(os.path.join(self.d, "c", "input_ss_125.scs"))
        self.assertIn('include "/pdk/mos.scs" section=mos_ss', text)
        self.assertIn("temp=125", text)
        self.assertIn("VDD=0.9", text)

    def test_dcmatch_snippet_names_the_statistics_method(self):
        code, out = run("netlist_tool.py", "snippet", "dcmatch")
        self.assertEqual(code, 0, out)
        self.assertIn("method=statistics variations=mismatch", out)


# ---------------------------------------------------------------- operating-point table

class TestOpTableInputs(unittest.TestCase):
    OP = {"XDUT.M1": {"id": 3.9e-05, "gm": 7.0e-04, "gds": 1.9e-05, "vgs": 0.45, "vds": 0.20, "vdsat": 0.094, "region": 3},
          "XDUT.M3": {"id": -3.9e-05, "gm": 4.9e-04, "gds": 5.9e-06, "vgs": -0.55, "vds": -0.55, "vdsat": -0.13, "region": 2},
          "XDUT.M5": {"id": 7.6e-05, "gm": 1.3e-03, "gds": 7.1e-05, "vgs": 0.43, "vds": 0.147, "vdsat": 0.098, "region": 3}}

    def go(self, expect):
        d = tmpdir()
        op = write(os.path.join(d, "op.json"), "\ufeff" + json.dumps(self.OP))      # BOM: PowerShell redirection writes one
        return run("op_table.py", "--op", op, "--expect", write(os.path.join(d, "e.csv"), expect))

    def test_suffix_currents_and_region_words(self):
        code, out = self.go("device,id,region\nM1,41.89u,sat\nM3,41.89uA,saturation\n")
        self.assertEqual(code, 0, out)
        self.assertIn("saturated by VDS", out)                 # weak inversion on purpose, VDS large enough
        self.assertIn("| gds | VGS |", out)
        self.assertIn("19uS", out)

    def test_weak_inversion_without_headroom_is_flagged(self):
        code, out = self.go("device,id,region\nM5,83.78u,sat\n")
        self.assertEqual(code, 1, out)
        self.assertIn("LOW HEADROOM", out)
        self.assertIn("region is not sat", out)

    def test_numeric_region_code_stays_exact(self):
        code, out = self.go("device,id,region\nM1,41.89u,2\n")
        self.assertEqual(code, 1, out)
        self.assertIn("region is not 2", out)

    def test_unreadable_current_is_reported_without_traceback(self):
        code, out = self.go("device,id\nM1,forty\n")
        self.assertNotEqual(code, 0)
        self.assertIn("cannot read the hand current", out)
        self.assertNotIn("Traceback", out)


# ---------------------------------------------------------------- dcmatch

DCM_OK = '''
***********************************************
DC Device Matching Analysis `dcmm' at V(VOUT,0)
***********************************************
SigmaOut        Sensitivity          DesignParameter      Contribution
6.321 mV                                                  XDUT.M4
                -0.00205997          par1(m)              -6.18 mV
4.67 mV                                                   XDUT.M2
                0.00150459           par1(m)              4.514 mV
393 uV                                                    XDUT.M6
                -0.000126679         par1(m)              -380 uV

V(VOUT,0) = 593.5 mV  +/- 10.92 mV  (3-sigma total variation)
spectre completes with 0 errors, 1 warning, and 2 notices.
'''
DCM_ZERO = '''
DC Device Matching Analysis `dcmm' at V(VOUT,0)
    No parameter is chosen for dcmatch analysis or sensitivity is insignificant.
V(VOUT,0) = 593.5 mV  +/- 0 V       (3-sigma total variation)
spectre completes with 0 errors, 6 warnings, and 6 notices.
'''


class TestDcmatchRow(unittest.TestCase):
    def test_parse(self):
        blocks = rtc.parse_dcmatch(DCM_OK)
        self.assertEqual(len(blocks), 1)
        self.assertAlmostEqual(blocks[0]["variation"], 10.92e-3)
        self.assertEqual(blocks[0]["nsigma"], 3)
        self.assertEqual([d[0] for d in blocks[0]["devices"]], ["XDUT.M4", "XDUT.M2", "XDUT.M6"])
        self.assertAlmostEqual(blocks[0]["devices"][2][1], 393e-6)

    def test_row_and_contributors(self):
        d = tmpdir()
        out_csv = os.path.join(d, "r.csv")
        code, out = run("results_to_csv.py", "dcmatch", write(os.path.join(d, "spectre.out"), DCM_OK), "--metric", "Vos3s",
                        "--condition", "tt_27", "--out", out_csv)
        self.assertEqual(code, 0, out)
        self.assertIn("XDUT.M4", out)
        rows = list(csv.reader(read(out_csv).splitlines()))
        self.assertEqual(rows[1][:2], ["Vos3s", "tt_27"])
        self.assertAlmostEqual(float(rows[1][2]), 10.92)

    def test_zero_variation_is_invalid_not_a_pass(self):
        d = tmpdir()
        out_csv = os.path.join(d, "r.csv")
        code, out = run("results_to_csv.py", "dcmatch", write(os.path.join(d, "spectre.out"), DCM_ZERO), "--metric", "Vos3s",
                        "--condition", "tt_27", "--out", out_csv)
        self.assertEqual(code, 1, out)
        self.assertIn("no mismatch", out)
        self.assertEqual(list(csv.reader(read(out_csv).splitlines()))[1], ["Vos3s", "tt_27", "INVALID"])


# ---------------------------------------------------------------- revision names

class TestCompareNames(unittest.TestCase):
    def test_names_before_the_files(self):
        d = tmpdir()
        spec = write(os.path.join(d, "spec.json"), json.dumps({"cell": "x", "conditions": ["tt"], "metrics": [
            {"name": "A0", "unit": "dB", "min": 30}]}))
        a = write(os.path.join(d, "a.csv"), "metric,condition,value\nA0,tt,29\n")
        b = write(os.path.join(d, "b.csv"), "metric,condition,value\nA0,tt,34\n")
        for args in (["--names", "base", "cand", a, b], [a, b, "--names", "base,cand"], [a, b, "--names", "base", "cand"]):
            code, out = run("spec_check.py", "compare", "--spec", spec, *args, folder=ANA)
            self.assertEqual(code, 0, out)
            self.assertIn("| base | cand |", out.replace("  ", " "))
            self.assertIn("Feasible", out)
        code, out = run("spec_check.py", "compare", "--spec", spec, a, b, "--names", "only_one", folder=ANA)
        self.assertNotEqual(code, 0)
        self.assertIn("1 names for 2 result files", out)


# ---------------------------------------------------------------- bridge helpers against a fake client

class FakeClient:
    def __init__(self, skill=None, shell=None):
        self.skill, self.shell, self.calls, self.shell_calls = skill or (lambda code: ""), shell or (lambda cmd: ""), [], []

    def execute_skill(self, code, timeout=None):
        self.calls.append(code)
        out = self.skill(code)
        errors = [out[1]] if isinstance(out, tuple) else []
        return SimpleNamespace(output=out[0] if isinstance(out, tuple) else out, errors=errors, warnings=[])

    def run_shell_command(self, cmd, timeout=None):
        self.shell_calls.append(cmd)
        return SimpleNamespace(output=self.shell(cmd), errors=[], ok=True)


class TestCdfValues(unittest.TestCase):
    def test_numbers_and_names(self):
        self.assertTrue(vb.same_cdf_value("180n", "180.0n"))
        self.assertTrue(vb.same_cdf_value("5.76u", "5.76e-06"))
        self.assertTrue(vb.same_cdf_value("4", "4"))
        self.assertFalse(vb.same_cdf_value("5.76u", "1.2u"))
        self.assertTrue(vb.same_cdf_value("WF1", "WF1"))
        self.assertFalse(vb.same_cdf_value("WF1", "WF1*12"))
        self.assertAlmostEqual(vb.eng_number("1meg"), 1e6)
        self.assertIsNone(vb.eng_number("WF1*12"))


class TestSetupMaestroGuards(unittest.TestCase):
    def test_skill_text(self):
        c = FakeClient()
        vb.setup_maestro(c, "LIB", "tb_x", "T", analyses={"stb": {"start": "1k", "probe": "/IPRB"}},
                         expr_outputs={"PM": 'getData("phaseMargin" ?result "stb_margin")'})
        code = c.calls[0]
        self.assertIn('maeGetAnalysis("T" "stb" ?includeEmpty t ?session sess)', code)     # keys are checked first
        self.assertIn('list("start" "probe")', code)
        self.assertLess(code.index('maeDeleteOutput("PM" "T"'), code.index('maeAddOutput("PM" "T"'))
        self.assertIn("maeCloseSession(?session sess ?forceClose t)", code)                # closed after an error too
        self.assertLess(code.index("errset(progn("), code.index("maeCloseSession"))

    def test_error_is_raised(self):
        c = FakeClient(skill=lambda code: ("nil", 'setup not saved: analysis stb has no option key ("probeInstance")'))
        with self.assertRaises(RuntimeError) as ctx:
            vb.setup_maestro(c, "LIB", "tb_x", "T", analyses={"stb": {"probeInstance": "/IPRB"}})
        self.assertIn("no option key", str(ctx.exception))


ROOT = "/sim/user/LIB/tb_x/maestro/results/maestro/Interactive.3"


class TestPointLogs(unittest.TestCase):
    def client(self, verdicts):
        logs = [f"{ROOT}/{pt}/T/psf/spectre.out" for pt in verdicts]

        def shell(cmd):
            if "-exec grep" in cmd:
                return "\n".join(f"{log}:{line}" for log, v in zip(logs, verdicts.values()) for line in v)
            return "\n".join(logs)
        return FakeClient(skill=lambda code: f'"{ROOT}/1/T/psf"', shell=shell)

    def test_all_points_ok(self):
        c = self.client({"1": ["spectre completes with 0 errors, 6 warnings, and 3 notices."],
                         "2": ["spectre completes with 0 errors, 5 warnings, and 3 notices."]})
        pts = vb.maestro_point_logs(c, "fnxSession1", "Interactive.3", "T")
        self.assertEqual([p["status"] for p in pts], ["ok", "ok"])
        self.assertEqual(pts[0]["log"], "1/T/psf/spectre.out")
        self.assertTrue(pts[0]["netlist"].endswith("/1/T/psf/../netlist/input.scs"))
        self.assertIn(f"find {ROOT} -name spectre.out", c.shell_calls[0])

    def test_failed_and_unfinished_points(self):
        c = self.client({"1": ["spectre completes with 0 errors, 6 warnings, and 3 notices."],
                         "2": ["Error found by spectre during circuit read-in.", "spectre completes with 1 error, 0 warnings, and 0 notices.",
                               "spectre terminated prematurely due to fatal error."],
                         "3": []})
        pts = vb.maestro_point_logs(c, "fnxSession1", "Interactive.3", "T")
        self.assertEqual([p["status"] for p in pts], ["ok", "failed", "failed"])
        self.assertIn("did not finish", pts[2]["errors"][0])

    def test_run_variants_uses_it_when_the_bridge_has_no_reader(self):
        c = self.client({"1": ["spectre completes with 0 errors, 6 warnings, and 3 notices."]})
        no_reader = {"virtuoso_bridge.virtuoso.maestro.reader.runs": None}     # import fails, as on an older bridge
        with mock.patch.dict(sys.modules, no_reader):
            self.assertEqual(rv.check_points(c, "LIB", "tb_x", "Interactive.3", vb=vb, session="fnxSession1", test="T"),
                             ("ok", "1 point(s) ok"))
            bad = self.client({"1": ["spectre terminated prematurely due to fatal error."]})
            status, note = rv.check_points(bad, "LIB", "tb_x", "Interactive.3", vb=vb, session="fnxSession1", test="T")
            self.assertEqual(status, "failed")
            self.assertEqual(rv.check_points(c, "LIB", "tb_x", "Interactive.3")[0], "unchecked")   # no session given

    def test_analysis_keys(self):
        c = FakeClient(skill=lambda code: '(("anaName" "stb") ("start" "") ("probe" "") ("usingProbeMode" nil))')
        keys = vb.maestro_analysis_keys(c, "LIB", "tb_x", "T", "stb")
        self.assertEqual(list(keys), ["anaName", "start", "probe", "usingProbeMode"])
        self.assertIn("?includeEmpty t", c.calls[0])


if __name__ == "__main__":
    unittest.main()
