"""Offline tests for the pure-Python tools of virtuoso-design-sim (no Virtuoso, no bridge)."""
import csv
import json
import math
import os
import subprocess
import sys
import unittest

import tempfiles

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "virtuoso-design-sim", "scripts"))
ANA = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "analog-design-methodology", "scripts"))
sys.path.insert(0, SIM)
import results_to_csv as rtc  # noqa: E402
import vb_helpers as vb  # noqa: E402  (imports only the standard library at module level)

# Child processes always write UTF-8 and the parent always decodes UTF-8, whatever the console code page
# (UTF-8 or a legacy ANSI/DBCS page) or PYTHONIOENCODING/PYTHONUTF8 of the terminal that runs the tests.
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))


def run(script, *args, folder=SIM):
    p = subprocess.run([sys.executable, os.path.join(folder, script), *map(str, args)], capture_output=True, **UTF8)
    return p.returncode, p.stdout + p.stderr


def tmp(suffix, text=None):
    fd, path = tempfiles.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        if text is not None:
            fh.write(text)
    return path


def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def rows_of(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return [tuple(r) for r in csv.reader(fh)]


class TestResultsToCsv(unittest.TestCase):
    def test_parse_skill_list(self):
        data = rtc.parse_skill_list('(("A0" 32.1) ("GBW" 6.1e+07) ("PM" nil) ("note" "a \\"b\\""))')
        self.assertEqual(data[0], ["A0", 32.1])
        self.assertEqual(data[1][1], 6.1e7)
        self.assertIsNone(data[2][1])
        self.assertEqual(data[3][1], 'a "b"')

    def test_scalars_and_append_replace(self):
        out = tmp(".csv")
        os.remove(out)
        code, msg = run("results_to_csv.py", "scalars", "--text",
                        '(("A0" 32.1) ("GBW" 6.1e+07) ("PM" nil) ("WAVE" srrWave:0x2f3a))', "--condition", "tt_27", "--out", out)
        self.assertEqual(code, 0, msg)
        self.assertIn("INVALID / NOT RUN: PM@tt_27, WAVE@tt_27", msg)
        code, msg = run("results_to_csv.py", "scalars", "--text", '(("PM" 63.5))', "--condition", "tt_27",
                        "--out", out, "--append", "--rename", "PM=PM")
        code, msg = run("results_to_csv.py", "scalars", "--text", '(("A0" 30.2))', "--condition", "ss_125", "--out", out, "--append")
        rows = rows_of(out)
        self.assertEqual(rows[0], ("metric", "condition", "value"))
        table = {(m, c): v for m, c, v in rows[1:]}
        self.assertEqual(float(table[("PM", "tt_27")]), 63.5)      # replaced, not duplicated
        self.assertEqual(float(table[("A0", "ss_125")]), 30.2)
        self.assertEqual(len(rows), 6)

    def test_detail_long_format_with_corner(self):
        src = tmp(".csv", "Maestro export\n\nPoint,Corner,Test,Output,Nominal,Spec,Pass/Fail\n"
                          "1,tt_27,MAIN,A0,32.1,> 30,pass\n1,tt_27,MAIN,GBW,61.5M,,\n1,ss_125,MAIN,A0,eval err,> 30,fail\n"
                          "1,ss_125,OTHER,A0,99,,\n")
        code, msg = run("results_to_csv.py", "detail", src, "--show-columns")
        self.assertIn("'Output'", msg)
        out = tmp(".csv")
        code, msg = run("results_to_csv.py", "detail", src, "--out", out, "--test", "MAIN")
        self.assertEqual(code, 0, msg)
        table = {(m, c): v for m, c, v in rows_of(out)[1:]}
        self.assertEqual(float(table[("GBW", "tt_27")]), 61.5e6)   # engineering suffix understood
        self.assertEqual(table[("A0", "ss_125")], "INVALID")
        self.assertEqual(len(table), 3)

    def test_detail_wide_format_and_explicit_columns(self):
        src = tmp(".csv", "Name,Typ,C_ss,C_ff\nA0,32,30.5,33\nIdd,50u,44u,58u\n")
        out = tmp(".csv")
        code, msg = run("results_to_csv.py", "detail", src, "--metric-col", "Name", "--cond-cols", "Typ,C_ss,C_ff", "--out", out)
        self.assertEqual(code, 0, msg)
        table = {(m, c): v for m, c, v in rows_of(out)[1:]}
        self.assertAlmostEqual(float(table[("Idd", "C_ff")]), 58e-6)
        code, msg = run("results_to_csv.py", "detail", src, "--metric-col", "Nope", "--out", out)
        self.assertNotEqual(code, 0)
        self.assertIn("Columns are", msg)

    def test_feeds_spec_check(self):
        out = tmp(".csv")
        run("results_to_csv.py", "scalars", "--text", '(("A0" 33.0) ("GBW" 6.0e+07))', "--condition", "tt", "--out", out)
        spec = tmp(".json", json.dumps({"cell": "x", "conditions": ["tt"], "metrics": [
            {"name": "A0", "min": 30, "target_margin_abs": 2}, {"name": "GBW", "min": 50e6}]}))
        code, msg = run("spec_check.py", "check", "--spec", spec, out, folder=ANA)
        self.assertEqual(code, 0, msg)
        self.assertIn("**Verdict: PASS**", msg)


class TestWaveToCsv(unittest.TestCase):
    def test_ocn_style_table_and_step_tool(self):
        tau = 1e-9
        lines = ['time (s)          VT("/out") (V)', ""]
        for i in range(0, 2001):
            t = i * 10e-12
            v = 0.2 + 0.5 * (1 - math.exp(-t / tau))
            lines.append(f"{t * 1e9:.3f}n     {v * 1e3:.4f}m")
        src = tmp(".txt", "\n".join(lines))
        out = tmp(".csv")
        code, msg = run("wave_to_csv.py", src, "--header", "time,v", "--out", out)
        self.assertEqual(code, 0, msg)
        self.assertIn("2001 rows", msg)
        code, msg = run("analog_calc.py", "step", out, "--tail-frac", "0.01", folder=ANA)
        self.assertEqual(code, 0, msg)
        self.assertIn("settling time", msg)

    def test_merge_and_errors(self):
        a = tmp(".txt", "freq mag\n1 40\n10 39.5\n100 20\n")
        b = tmp(".txt", "freq phase\n1 -1\n10 -10\n100 -85\n")
        out = tmp(".csv")
        code, msg = run("wave_to_csv.py", a, "--merge", b, "--header", "freq,mag_db,phase_deg", "--out", out)
        self.assertEqual(code, 0, msg)
        self.assertEqual(rows_of(out)[3], ("100.0", "20.0", "-85.0"))
        short = tmp(".txt", "1 2\n")
        code, msg = run("wave_to_csv.py", a, "--merge", short, "--header", "f,a,b", "--out", out)
        self.assertNotEqual(code, 0)
        empty = tmp(".txt", "no numbers here\n")
        code, msg = run("wave_to_csv.py", empty, "--header", "x,y", "--out", out)
        self.assertIn("no numeric rows", msg)
        flat = tmp(".txt", "0 0.9\n1 0.9\n2 0.9\n")
        code, msg = run("wave_to_csv.py", flat, "--header", "time,v", "--out", out)
        self.assertIn("constant", msg)


NETLIST = '''// Generated netlist
simulator lang=spectre
global 0
parameters vdd=1.0 W1=10u \\
    ITAIL=50u
include "/pdk/models/spectre/models.scs" section=corner_tt
include "/pdk/models/spectre/res.scs" section=res_tt
M1 (out inp tail 0) nmos_core w=W1 l=100n
V0 (vddn 0) vsource dc=vdd type=dc
simulatorOptions options psfversion="1.4.0" reltol=1e-3 temp=27 tnom=27
tran tran stop=3u errpreset=moderate
dcOp dc
saveOptions options save=allpub
'''


class TestNetlistTool(unittest.TestCase):
    def setUp(self):
        self.src = tmp(".scs", NETLIST)

    def test_info(self):
        code, msg = run("netlist_tool.py", "info", self.src)
        self.assertIn("vdd=1.0, W1=10u, ITAIL=50u", msg)       # continuation line joined
        self.assertIn("section=corner_tt", msg)
        self.assertIn("temp: 27", msg)
        self.assertIn("analysis: tran tran stop=3u", msg)

    def test_edit(self):
        out = tmp(".scs")
        code, msg = run("netlist_tool.py", "edit", self.src, "--out", out, "--set-section", "corner_ss", "--only-file", "models.scs",
                        "--temp", "125", "--param", "vdd=0.9", "--param", "CC=1p", "--save", "out inp M1:gm",
                        "--add-analysis", "stbLoop stb start=1 stop=10G dec=20 probe=IPRB0", "--remove-analysis", "tran")
        self.assertEqual(code, 0, msg)
        text = read_text(out)
        self.assertIn('models.scs" section=corner_ss', text)
        self.assertIn('res.scs" section=res_tt', text)          # untouched because of --only-file
        self.assertIn("vdd=0.9", text)
        self.assertIn("parameters CC=1p", text)
        self.assertIn("temp=125 tnom=27", text)
        self.assertIn("save=selected", text)
        self.assertIn("save out inp M1:gm", text)
        self.assertIn("stbLoop stb", text)
        self.assertNotIn("tran tran", text)
        self.assertIn("dcOp dc", text)
        self.assertEqual(read_text(self.src), NETLIST)   # original untouched

    def test_warning_when_no_section(self):
        src = tmp(".scs", "simulator lang=spectre\nR0 (a 0) resistor r=1k\n")
        out = tmp(".scs")
        code, msg = run("netlist_tool.py", "edit", src, "--out", out, "--set-section", "ff", "--temp", "-40")
        self.assertNotEqual(code, 0)
        self.assertIn("corner was NOT changed", msg)
        self.assertIn("cornerTemp options temp=-40", read_text(out))

    def test_corners_matrix_and_snippet(self):
        matrix = tmp(".json", json.dumps({"tt_27": {"section": "corner_tt", "temp": 27},
                                          "ss_125": {"section": "corner_ss", "temp": 125, "params": {"vdd": "0.9"}}}))
        d = tempfiles.mkdtemp()
        code, msg = run("netlist_tool.py", "corners", self.src, "--matrix", matrix, "--out-dir", d, "--only-file", "models.scs")
        self.assertEqual(code, 0, msg)
        files = sorted(os.listdir(d))
        self.assertEqual(len(files), 2)
        ss = read_text(os.path.join(d, [f for f in files if "ss_125" in f][0]))
        self.assertIn("section=corner_ss", ss)
        self.assertIn("vdd=0.9", ss)
        code, msg = run("netlist_tool.py", "snippet", "stb")
        self.assertIn("probe=IPRB0", msg)
        self.assertIn("spectre -h stb", msg)


class TestOpTable(unittest.TestCase):
    def test_nested_and_flat_shapes(self):
        nested = {"file": "dcOpInfo.info", "signals": {
            "I0.M1": {"id": 2.6e-05, "gm": 3.9e-04, "vds": 0.42, "vdsat": 0.11, "region": 2},
            "I0.M5": {"id": 8.0e-05, "gm": 6.0e-04, "vds": 0.12, "vdsat": 0.10, "region": 1}}}
        flat = {"signals": {"I0.M1:id": 2.6e-05, "I0.M1:gm": 3.9e-04, "I0.M1:vds": 0.42, "I0.M1:vdsat": 0.11,
                            "I0.M5:ids": -8.0e-05, "I0.M5:vds": 0.12, "I0.M5:vdsat": 0.10}}
        expect = tmp(".csv", "device,id,region\nM1,25u,2\nM5,50u,2\nM9,10u,\n".replace("25u", "25e-6").replace("50u", "50e-6").replace("10u", "10e-6"))
        for shape in (nested, flat):
            code, msg = run("op_table.py", "--op", tmp(".json", json.dumps(shape)), "--expect", expect)
            self.assertEqual(code, 1, msg)
            self.assertIn("| M1 | 26uA | 25uA | 1.04 |", msg)
            self.assertIn("ID off by +60%", msg)
            self.assertIn("LOW HEADROOM", msg)
            self.assertIn("| M9 | - | - | - | - | - | - | - | - | - | - | - | NOT FOUND", msg)
        self.assertIn("region is not 2", run("op_table.py", "--op", tmp(".json", json.dumps(nested)), "--expect", expect)[1])

    def test_pass_and_empty(self):
        ok = {"M1": {"id": 2.5e-05, "vds": 0.4, "vdsat": 0.1}}
        expect = tmp(".csv", "device,id\nM1,2.5e-05\n")
        code, msg = run("op_table.py", "--op", tmp(".json", json.dumps(ok)), "--expect", expect)
        self.assertEqual(code, 0, msg)
        self.assertIn("matches the hand design", msg)
        code, msg = run("op_table.py", "--op", tmp(".json", json.dumps({"x": "y"})))
        self.assertEqual(code, 2)


class TestRunVariants(unittest.TestCase):
    def setUp(self):
        self.base = tmp(".json", json.dumps({"W1": "10u", "ITAIL": "50u", "CC": "1.1p", "VB": "vdd/2"}))

    def test_dry_run_plan(self):
        code, msg = run("run_variants.py", "--lib", "L", "--tb-cell", "tb", "--base-vars", self.base,
                        "--knobs", "W1,ITAIL", "--pert", "20", "--out-dir", "sens", "--condition", "tt_27", "--dry-run")
        self.assertEqual(code, 0, msg)
        self.assertIn("PLAN: 3 runs", msg)
        self.assertIn("W1: 10u -> 1.2e-05", msg)
        self.assertIn('--pert "ITAIL+20%=', msg)
        self.assertIn("ITAIL+20pct.csv", msg)
        self.assertIn("spec_check.py sens", msg)

    def test_errors_and_explicit_variants(self):
        code, msg = run("run_variants.py", "--lib", "L", "--tb-cell", "tb", "--base-vars", self.base, "--knobs", "NOPE", "--dry-run")
        self.assertEqual(code, 2)
        code, msg = run("run_variants.py", "--lib", "L", "--tb-cell", "tb", "--base-vars", self.base, "--knobs", "VB", "--dry-run")
        self.assertIn("cannot scale non-numeric", msg)
        var = tmp(".json", json.dumps({"code0": {"CC": "0.8p"}, "code1": {"CC": "1.4p"}}))
        code, msg = run("run_variants.py", "--lib", "L", "--tb-cell", "tb", "--base-vars", self.base, "--variants", var, "--dry-run")
        self.assertEqual(code, 0, msg)
        self.assertIn("PLAN: 3 runs", msg)                       # baseline added automatically


class _Result:
    def __init__(self, **metadata):
        self.metadata = metadata


class MaestroCompletionUnknown(TimeoutError):  # same shape as the bridge's exception of that name
    def __init__(self, history):
        super().__init__("Simulation did not finish within 5s")
        self.result = _Result(history=history, completion_marker="/tmp/vb_sim_done_ab12", simulation_start_sent=True)


class FakeMaestro:
    """Records every call; run_and_wait behaviour is scripted per run (value, or exception to raise)."""

    def __init__(self, script):
        self.script, self.calls, self.runs = list(script), [], 0

    def list_session_states(self):
        return []

    def open_gui_session(self, lib, cell, timeout=60):
        self.calls.append(("open", lib, cell))
        return f"fnxSession{len([c for c in self.calls if c[0] == 'open'])}"

    def save_setup(self, lib, cell, session=None):
        self.calls.append(("save", session))

    def run_and_wait(self, session=None, timeout=600):
        self.calls.append(("run", session))
        self.runs += 1
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return f'"Interactive.{self.runs}"', step

    def close_gui_session(self, session, save=True):
        self.calls.append(("close", session))


class TestRunVariantsFakeBridge(unittest.TestCase):
    """run_variants.py against a scripted fake bridge: statuses, session handling and base restore."""

    BASE = {"W1": "10u", "ITAIL": "50u"}

    def go(self, script, readback='(("VOUT_DC" 0.2) ("GAIN" 12.5))', extra=(), points=("ok", "1 point(s) ok")):
        import run_variants as rv
        from unittest import mock
        self.out = tempfiles.mkdtemp()
        base = tmp(".json", json.dumps(self.BASE))
        self.maestro = FakeMaestro(script)
        client = type("Client", (), {"maestro": self.maestro})()
        self.setups = []
        readback_fn = readback if callable(readback) else (lambda c, s, t, h: readback)
        args = ["--lib", "L", "--tb-cell", "tb", "--test", "T", "--base-vars", base, "--knobs", "W1,ITAIL",
                "--out-dir", self.out, *extra]
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(vb, "get_client", return_value=client), \
                mock.patch.object(vb, "setup_maestro", side_effect=lambda c, l, cell, t, variables: self.setups.append(dict(variables))), \
                mock.patch.object(vb, "read_maestro_scalars", side_effect=readback_fn), \
                mock.patch.object(rv, "check_points", return_value=points), \
                redirect_stdout(out), redirect_stderr(err):
            code = rv.main(args)
        self.text = out.getvalue() + err.getvalue()
        status_file = os.path.join(self.out, "run_status.json")
        self.status = json.loads(read_text(status_file)) if os.path.exists(status_file) else None
        return code

    def closed(self):
        return [c[1] for c in self.maestro.calls if c[0] == "close"]

    def test_all_runs_valid_write_csvs_and_restore_base(self):
        code = self.go(["done", "done", "done"])
        self.assertEqual(code, 0, self.text)
        self.assertEqual([r["status"] for r in self.status["runs"].values()], ["VALID"] * 3)
        self.assertEqual(self.setups[-1], self.BASE)                       # base written back last
        self.assertTrue(self.status["base_restored"])
        self.assertEqual(self.closed(), ["fnxSession1", "fnxSession2", "fnxSession3"])
        self.assertEqual(sorted(os.listdir(self.out)), ["ITAIL+20pct.csv", "W1+20pct.csv", "base.csv", "run_status.json"])

    def test_completion_unknown_leaves_session_and_setup_alone(self):
        code = self.go(["done", MaestroCompletionUnknown('"Interactive.2"'), "done"])
        self.assertEqual(code, 3, self.text)
        self.assertEqual(self.closed(), ["fnxSession1"])                   # the running session stays open
        self.assertEqual(self.maestro.runs, 2)                             # no third run started
        self.assertNotEqual(self.setups[-1], self.BASE)                    # base NOT restored
        runs = self.status["runs"]
        self.assertEqual([r["status"] for r in runs.values()], ["VALID", "UNKNOWN", "NOT_RUN"])
        self.assertEqual(self.status["state_unknown"]["history"], "Interactive.2")
        self.assertFalse(self.status["base_restored"])
        self.assertIn("STATE UNKNOWN", self.text)
        self.assertIn("--restore-only --close-session fnxSession2", self.text)

    def test_plain_timeout_without_bridge_record_is_also_unknown(self):
        self.assertEqual(self.go([TimeoutError("socket timed out")]), 3)
        self.assertEqual(self.closed(), [])

    def test_ctrl_c_during_a_run_is_unknown(self):
        self.assertEqual(self.go(["done", KeyboardInterrupt()]), 3)
        self.assertEqual(self.closed(), ["fnxSession1"])

    def test_run_not_started_closes_session_and_restores_base(self):
        exc = RuntimeError("cannot start")
        exc.result = _Result(outcome="not_started", simulation_start_sent=False)
        code = self.go(["done", exc, "done"])
        self.assertEqual(code, 1, self.text)
        self.assertEqual([r["status"] for r in self.status["runs"].values()], ["VALID", "ERROR", "NOT_RUN"])
        self.assertEqual(self.closed(), ["fnxSession1", "fnxSession2"])
        self.assertEqual(self.setups[-1], self.BASE)

    def test_done_with_failed_points_is_invalid_and_the_sequence_continues(self):
        code = self.go(["done", "done", "done"], points=("failed", "1 of 1 point(s) failed: 1/psf/spectre.out: failed"))
        self.assertEqual(code, 1)
        self.assertEqual([r["status"] for r in self.status["runs"].values()], ["INVALID"] * 3)
        self.assertEqual(sorted(os.listdir(self.out)), ["run_status.json"])  # no CSV from an invalid run
        self.assertEqual(self.setups[-1], self.BASE)

    def test_nil_output_is_partial_and_readback_error_is_invalid(self):
        self.go(["done", "done", "done"], readback='(("VOUT_DC" 0.2) ("GAIN" nil))')
        self.assertEqual(self.status["runs"]["base"]["status"], "PARTIAL")
        self.assertIn("GAIN", self.status["runs"]["base"]["reason"])

        def boom(c, s, t, h):
            raise RuntimeError("read_maestro_scalars failed: ['*Error* maeOpenResults']")
        code = self.go(["done", "done", "done"], readback=boom)
        self.assertEqual(code, 1)
        self.assertEqual(self.status["runs"]["base"]["status"], "INVALID")
        self.assertEqual(len(self.closed()), 3)                          # sessions still closed

    def test_unchecked_points_are_not_reported_valid(self):
        code = self.go(["done", "done", "done"], points=("unchecked", "this virtuoso-bridge version cannot read point logs"))
        self.assertEqual(code, 0, self.text)                              # usable for trends, so not an error
        runs = self.status["runs"]
        self.assertEqual([r["status"] for r in runs.values()], ["UNCHECKED"] * 3)
        self.assertIn("point logs not read", runs["base"]["reason"])
        self.assertIn("UNCHECKED: ['base'", self.text)
        self.assertIn("base.csv", os.listdir(self.out))                   # CSV still written
        self.go(["done", "done", "done"], extra=["--no-point-check"])
        self.assertEqual(self.status["runs"]["base"]["status"], "UNCHECKED")
        self.go(["done", "done", "done"], readback='(("VOUT_DC" 0.2) ("GAIN" nil))', points=("unchecked", "no log"))
        self.assertEqual(self.status["runs"]["base"]["status"], "PARTIAL")
        self.assertIn("point logs not read", self.status["runs"]["base"]["reason"])

    def test_judge_never_calls_an_unchecked_run_valid(self):
        import run_variants as rv
        rows = [("GAIN", "nominal", "12.5")]
        self.assertEqual(rv.judge("done", "ok", "1 point(s) ok", rows, "")[0], "VALID")
        for points in ("unchecked", "", "something else"):
            self.assertEqual(rv.judge("done", points, "note", rows, "")[0], "UNCHECKED")
        self.assertEqual(rv.judge("done", "failed", "note", rows, "")[0], "INVALID")

    def test_profile_and_workdir_are_recorded(self):
        self.go(["done", "done", "done"], extra=["--profile", "v2"])
        self.assertEqual(self.status["profile"], "v2")
        self.assertIn("Bridge profile: v2", self.text)
        self.assertEqual(self.status["virtuoso_workdir"], "")              # fake client cannot be asked
        self.go(["done", "done", "done"])
        self.assertEqual(self.status["profile"], "")
        self.assertIn("Bridge profile: not pinned", self.text)

    def test_restore_only_closes_then_restores(self):
        code = self.go([], extra=["--restore-only", "--close-session", "fnxSession9"])
        self.assertEqual(code, 0, self.text)
        self.assertEqual(self.closed(), ["fnxSession9"])
        self.assertEqual(self.setups, [self.BASE])
        self.assertEqual(self.maestro.runs, 0)


class TestSeriesCsv(unittest.TestCase):
    def test_tran_ac_dc(self):
        tran = {"time": [0j, 1e-9 + 0j, 2e-9 + 0j], "VOUT": [0.1 + 0j, 0.5 + 0j, 0.9 + 0j]}
        header, rows = vb.series_csv_rows(tran, "VOUT", "tran.tran.tran")
        self.assertEqual(header, ["time", "v"])
        self.assertEqual(rows[2], [2e-9, 0.9])
        freqs = [10 ** (k / 10) for k in range(0, 61)]
        loop = [100 / (1 + 1j * f / 1e3) ** 3 for f in freqs]           # phase goes past -180: must be unwrapped
        header, rows = vb.series_csv_rows({"freq": freqs, "loopGain": loop}, "loopGain", "stb.stb")
        self.assertEqual(header, ["freq", "mag_db", "phase_deg"])
        self.assertAlmostEqual(rows[0][1], 40.0, delta=0.01)
        self.assertLess(rows[-1][2], -250)                              # unwrapped toward -270 deg
        header, rows = vb.series_csv_rows({"dc": [0.0, 0.5, 1.0], "VOUT": [0.9, 0.5, 0.1]}, "VOUT", "dcSweep.dc")
        self.assertEqual(header, ["dc", "v"])
        with self.assertRaises(KeyError):
            vb.series_csv_rows(tran, "NOPE")


if __name__ == "__main__":
    unittest.main()
