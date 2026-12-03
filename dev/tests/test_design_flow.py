"""Design-flow tracker (stage gates in design_state.md) and the Maestro corner writer. Synthetic data only.

The tracker is what lets a small model continue after a compacted context: it must never tick a gate out of order,
never accept a result file that does not exist, and must stop a tuning loop after three failed tries.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace

import tempfiles

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.normpath(os.path.join(HERE, "..", "..", "skills"))
ANA = os.path.join(SKILLS, "analog-design-methodology")
SIM = os.path.join(SKILLS, "virtuoso-design-sim", "scripts")
sys.path.insert(0, os.path.join(ANA, "scripts"))
sys.path.insert(0, SIM)
import design_flow as df  # noqa: E402
import skill_mcp_server as mcp  # noqa: E402
import vb_helpers as vb  # noqa: E402

UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))


def flow(*args):
    p = subprocess.run([sys.executable, os.path.join(ANA, "scripts", "design_flow.py"), *map(str, args)], capture_output=True, **UTF8)
    return p.returncode, p.stdout + p.stderr


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestDesignFlow(unittest.TestCase):
    def setUp(self):
        self.root = tempfiles.mkdtemp(prefix="flow 測試 ")           # space and non-ASCII on purpose
        self.work = os.path.join(self.root, "work")

    def close_until(self, last):
        for gid in df.ORDER[:df.ORDER.index(last) + 1]:
            rc, out = flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
            self.assertEqual(rc, 0, out)

    def test_template_and_tool_have_the_same_gates(self):
        template = read(os.path.join(ANA, "templates", "design_state.md"))
        lines = [ln for ln in template.splitlines() if df.GATE_LINE.match(ln)]
        self.assertEqual(lines, [f"- [ ] {gid} {title}" for gid, title, _ in df.GATES])
        self.assertIn("design_flow", mcp.RUNNABLE)                  # callable through MCP run_tool too
        for heading in ("## Now", "## 0. Target", "## 1. Spec summary", "## 5. Iteration log", "## 5d. Fixed assumptions", "## 8. Active files"):
            self.assertIn(heading, template)

    def test_no_state_prints_the_intake_steps(self):
        os.makedirs(os.path.join(self.root, "sub"))
        with open(os.path.join(self.root, "sub", "design_state.md"), "w", encoding="utf-8") as fh:
            fh.write("# x\n")
        rc, out = flow("next", "--dir", self.root)
        self.assertEqual(rc, 0)
        self.assertIn("No design_state.md", out)
        self.assertIn("Inspect, do not ask", out)
        self.assertIn("Found a state file in: sub", out)

    def test_init_next_and_order(self):
        rc, out = flow("init", "--dir", self.work, "--cell", "my_ota", "--lib", "my_lib")
        self.assertEqual(rc, 0, out)
        self.assertIn("STAGE  S1 Spec", out)
        self.assertIn("NEXT   S1.1", out)
        self.assertIn("FILL", out)                                  # target fields still hold placeholders
        self.assertIn(f'--dir "{self.work}"', out)                  # a path with a space is printed quoted
        text = read(os.path.join(self.work, "design_state.md"))
        self.assertIn("# Design state: my_ota", text)
        self.assertIn("`my_lib` / `my_ota` / `tb_my_ota`", text)
        self.assertRegex(text, r"- State created: \d{4}-\d{2}-\d{2} \d{2}:\d{2}")

        rc, out = flow("init", "--dir", self.work, "--cell", "other")          # never overwrites
        self.assertIn("already exists: not changed", out)
        self.assertIn("my_ota", read(os.path.join(self.work, "design_state.md")))

        rc, out = flow("gate", "S4.1", "--evidence", "check_and_save err=0", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("S1.1 is still open", out)
        rc, out = flow("gate", "S1.1", "--evidence", "ok", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("--evidence needs", out)
        rc, out = flow("gate", "S9.9", "--evidence", "something real", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("unknown gate", out)

    def test_evidence_file_must_exist(self):
        flow("init", "--dir", self.work, "--cell", "c")
        rc, out = flow("gate", "S1.1", "--evidence", "see results/nominal.csv", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("evidence file not found on this machine: results/nominal.csv", out)
        os.makedirs(os.path.join(self.work, "results"))
        open(os.path.join(self.work, "results", "nominal.csv"), "w").close()
        rc, out = flow("gate", "S1.1", "--evidence", "see results/nominal.csv", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertIn("Closed S1.1", out)
        rc, out = flow("gate", "S1.2", "--evidence", "nominal.csv row count 12", "--dir", self.work)     # found below the work folder
        self.assertEqual(rc, 0, out)
        rc, out = flow("gate", "S1.3", "--evidence", "remote /sim/u/run1/out.csv, 17 corners", "--dir", self.work)   # host path: not checked
        self.assertEqual(rc, 0, out)
        rc, out = flow("gate", "S1.4", "--evidence", "spectre.out 0 errors, user said yes", "--dir", self.work)       # a log name in words is fine
        self.assertEqual(rc, 0, out)
        self.assertIn("STAGE  S2 Topology", out)

    def test_skip_reopen_and_status(self):
        flow("init", "--dir", self.work, "--cell", "c")
        self.close_until("S7.2")
        rc, out = flow("skip", "S7.3", "--reason", "no")
        self.assertEqual(rc, 1)
        rc, out = flow("skip", "S7.3", "--reason", "no matching-sensitive spec in spec.json", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertIn("NEXT   S7.4", out)
        rc, out = flow("status", "--dir", self.work)
        self.assertIn("Stage: S7 Corners and mismatch", out)
        self.assertIn("Done: S1 Spec, S2 Topology, S3 Hand design, S4 Build and prove the bench, S5 Nominal measurement, S6 Tune", out)
        self.assertIn("Not run: S7.3 (no matching-sensitive spec in spec.json", out)
        self.assertIn("Not verified yet: S7.4, S8.1, S9.1", out)

        rc, out = flow("reopen", "S6.2", "--reason", "W of the input pair changed", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertIn("Reopened: S6.2, S7.1, S7.2.", out)           # the skipped gate stays NOT RUN
        self.assertIn("NEXT   S6.2", out)
        self.assertIn("NOW", out)
        text = read(os.path.join(self.work, "design_state.md"))
        self.assertIn("- [x] S6.1", text)
        self.assertIn("- [ ] S6.2 final sizes written into the Virtuoso cell", text)
        self.assertIn("- [~] S7.3", text)

        for gid in ("S6.2", "S7.1", "S7.2", "S7.4", "S8.1", "S9.1"):
            rc, out = flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
            self.assertEqual(rc, 0, out)
        self.assertIn("all 21 gates closed", out)
        self.assertIn("NOT RUN S7.3", out)

    def test_three_failed_tries_escalate(self):
        flow("init", "--dir", self.work, "--cell", "c")
        for k in (1, 2):
            rc, out = flow("log", "--change", f"W1 10u -> {10 + k}u", "--why", "more gm | GBW up", "--result", "GBW 48M", "--kept", "no", "--dir", self.work)
            self.assertEqual(rc, 0, out)
            self.assertNotIn("ESCALATE", out)
        rc, out = flow("log", "--change", "W1 12u -> 13u", "--why", "more gm", "--result", "GBW 48M", "--kept", "no", "--dir", self.work)
        self.assertIn("Failed tries in a row: 3", out)
        self.assertIn("ESCALATE", out)
        self.assertIn("Do not report 'physical limit'", out)
        rc, out = flow("next", "--dir", self.work)
        self.assertIn("ESCALATE", out)                              # repeated at the start of the next turn
        rc, out = flow("log", "--change", "L1 2x", "--why", "lower gds", "--result", "GBW 61M", "--kept", "yes", "--dir", self.work)
        self.assertIn("Failed tries in a row: 0", out)
        rows = [ln for ln in read(os.path.join(self.work, "design_state.md")).splitlines() if ln.startswith("| 4 |")]
        self.assertEqual(len(rows), 1)
        self.assertIn("more gm / GBW up", read(os.path.join(self.work, "design_state.md")))     # a '|' in the text cannot break the table

    def test_verify_mode_note_and_old_file_upgrade(self):
        rc, out = flow("init", "--dir", self.work, "--cell", "c", "--mode", "verify")
        text = read(os.path.join(self.work, "design_state.md"))
        for gid in df.VERIFY_SKIPS:
            self.assertRegex(text, rf"- \[~\] {gid} .*NOT RUN: verification-only task")
        flow("note", "corner run in runs/pvt, table in runs/pvt/all.csv", "--dir", self.work)
        flow("note", "second note replaces the first", "--dir", self.work)
        rc, out = flow("next", "--dir", self.work)
        self.assertIn("NOW    ", out)
        self.assertIn("second note replaces the first", out)
        self.assertNotIn("corner run in runs/pvt", read(os.path.join(self.work, "design_state.md")))

        old = os.path.join(self.root, "old")
        os.makedirs(old)
        with open(os.path.join(old, "design_state.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write("# Design state: legacy\r\n\r\n## 0. Target\r\n- Spec file: `spec.json`\r\n\r\n## 7. Open items\r\n- keep me\r\n")
        rc, out = flow("next", "--dir", old)
        self.assertIn("has no gate list", out)
        rc, out = flow("init", "--dir", old, "--cell", "legacy")
        self.assertIn("gate list added, nothing else changed", out)
        with open(os.path.join(old, "design_state.md"), encoding="utf-8", newline="") as fh:
            upgraded = fh.read()
        self.assertIn("- keep me\r\n", upgraded)                    # content and line endings kept
        self.assertIn("- [ ] S1.1", upgraded)
        rc, out = flow("next", "--dir", old)
        self.assertIn("NEXT   S1.1", out)

    def test_script_sprawl_and_legacy_files_are_flagged(self):
        os.makedirs(self.work)
        legacy = os.path.join(self.root, "old_try.py")
        open(legacy, "w").close()
        past = time.time() - 86400 * 3
        os.utime(legacy, (past, past))
        flow("init", "--dir", self.work, "--cell", "c")
        for k in range(df.MAX_SCRIPTS + 1):
            open(os.path.join(self.work, f"opt{k}.py"), "w").close()
        rc, out = flow("next", "--dir", self.work)
        self.assertIn(f"{df.MAX_SCRIPTS + 1} .py files in the work folder. Do not write another variant", out)
        self.assertIn("1 script/netlist/CSV files here are older than this design state and not listed in '8. Active files': legacy", out)
        with open(os.path.join(self.work, "design_state.md"), "a", encoding="utf-8") as fh:
            fh.write("| old_try.py | still the active sweep script |\n")
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("legacy", out)                             # a file listed as active is not legacy


class TestStallAndMemory(unittest.TestCase):
    """Regression: a model that adopted the gates kept sweeping at one gate without logging a try,
    wrote new scripts, and deleted the 'State created' line while editing the file by hand."""

    def setUp(self):
        self.root = tempfiles.mkdtemp(prefix="flow stall ")
        self.work = os.path.join(self.root, "design")

    def later(self):
        """Pretend that the last counted `next` was more than STALL_GAP ago: the following call is a new turn."""
        path = os.path.join(self.work, df.SIDE)
        side = json.loads(read(path))
        side["counted"] = side.get("counted", 0) - df.STALL_GAP - 1
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(side, fh)

    def test_calls_close_together_are_one_turn(self):
        """a model that calls `next` after every small step must not be declared stalled within seconds."""
        flow("init", "--dir", self.work, "--cell", "c")
        for _ in range(3 * df.STALL_TURNS):
            rc, out = flow("next", "--dir", self.work)
            self.assertNotIn("STALLED", out)
        self.assertEqual(json.loads(read(os.path.join(self.work, df.SIDE)))["turns"], 1)

    def test_same_gate_for_many_turns_is_stalled(self):
        flow("init", "--dir", self.work, "--cell", "c")
        for gid in df.ORDER[:df.ORDER.index("S3.1") + 1]:
            flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)   # gate/init do not count as turns
        for turn in range(1, df.STALL_TURNS):
            rc, out = flow("next", "--dir", self.work)
            self.later()
            self.assertNotIn("STALLED", out, f"turn {turn}")
            self.assertIn("TRIES  0 in the iteration log", out)        # S3.2 is reached by trying: the log is shown
        rc, out = flow("next", "--dir", self.work)
        self.assertIn(f"STALLED: S3.2 has been the next step for {df.STALL_TURNS} turn(s)", out)
        self.assertLess(out.index("STALLED"), out.index("NEXT   S3.2"))   # read before the routine lines
        self.assertIn("act on the FIRST line that is true", out)          # a fixed order, so that any model takes the same exit
        self.assertIn("close the gate with it now", out)                  # 1. a passing result exists: stop optimising
        self.assertIn("5d. Fixed assumptions", out)                       # 4. one more try must change a fixed assumption
        self.assertIn("Only line 5 goes to the user", out)                # the user is the last resort, not the first
        rc, out = flow("status", "--dir", self.work)
        self.assertIn("Stalled: S3.2 has been the next step", out)       # the user sees it too
        self.assertIn("0 tries logged", out)

        flow("log", "--change", "W 10u -> 14u", "--why", "more gm", "--result", "peak +0.8 dB", "--kept", "yes", "--dir", self.work)
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("STALLED", out)                                 # recorded progress buys two more turns ...
        self.assertIn("TRIES  1 in the iteration log", out)
        for _ in range(2):
            self.later()
            rc, out = flow("next", "--dir", self.work)
        self.assertIn("STALLED", out)                                    # ... it does not restart the clock
        for _ in range(8):                                               # regression: 'kept yes' was logged for
            flow("log", "--change", "model", "--why", "fit", "--result", "better fit", "--kept", "yes", "--dir", self.work)
        for _ in range(2 * df.STALL_TURNS):                              # analysis that did not move the gate
            self.later()
            rc, out = flow("next", "--dir", self.work)
        self.assertIn("STOP: S3.2 has been the next step", out)          # the budget has a ceiling
        self.assertIn("do exactly ONE of these three", out)
        self.assertNotIn("HOW   ", out)                                  # no how-to that invites more work
        rc, out = flow("status", "--dir", self.work)
        self.assertIn("Stop level: close it, skip it, or ask the user", out)
        flow("gate", "S3.2", "--evidence", "prediction passes: 3.6 dB at the target, slack 280 mV", "--dir", self.work)
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("STALLED", out)                                 # a closed gate starts the count again
        self.assertIn("NEXT   S4.1", out)

    def test_brief_for_the_turn_hook(self):
        """The harness calls `brief --turn` at every user message, so the tracker does not depend on the model
        remembering to call `next` (regression: three 'continue' turns without one call)."""
        rc, out = flow("brief", "--turn", "--dir", self.root)
        self.assertEqual((rc, out.strip()), (0, ""))                     # no design here: the hook adds nothing
        flow("init", "--dir", self.work, "--cell", "c")
        path = os.path.join(self.work, "design_state.md")
        with open(os.path.join(self.work, "spec.json"), "w", encoding="utf-8") as fh:
            json.dump({"cell": "c", "conditions": ["tt"], "metrics": [{"name": "GAIN", "unit": "dB", "min": 3},
                                                                      {"name": "IDD", "unit": "mA", "objective": "minimize"}]}, fh)
        text = re.sub(r"`<[^`\n]*>`", "`set`", read(path))               # the target section is filled
        table = "| metric | limit | unit | conditions | source (user / ASSUMED) |\n|---|---|---|---|---|\n"
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace(table, table + "| GAIN | >= 3 | dB | all | user |\n"))
        for gid in df.ORDER[:df.ORDER.index("S3.1") + 1]:
            rc, out = flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
            self.assertEqual(rc, 0, out)
        rc, out = flow("brief", "--turn", "--dir", self.work)
        self.assertIn("NEXT   S3.2", out)
        self.assertNotIn("[open]", out)                                  # shorter than `next`: no gate list of the stage
        self.assertIn("IDD (minimize): an objective without a limit, so any value passes here", out)
        self.assertIn("Take the first point that passes", out)
        self.assertIn("USER   No design choice is waiting for the user", out)
        self.assertIn("Safety questions", out)
        for _ in range(df.STALL_TURNS - 1):                              # every hook call is a user turn: no time gap needed
            rc, out = flow("brief", "--turn", "--dir", self.work)
        self.assertIn("STALLED: S3.2", out)
        self.assertNotRegex(out, r"\(\d+\.\d+ h\)")                      # brief has no wall-clock hours, so prompt cache stays valid
        _, next_out = flow("next", "--dir", self.work)
        self.assertRegex(next_out, r"\(\d+\.\d+ h\)")                    # interactive `next` still shows hours
        self.assertEqual(json.loads(read(os.path.join(self.work, df.SIDE)))["turns"], df.STALL_TURNS)
        rc, out = flow("brief", "--dir", self.work)                      # a refresh inside a turn does not count
        self.assertEqual(json.loads(read(os.path.join(self.work, df.SIDE)))["turns"], df.STALL_TURNS)
        for gid in df.ORDER[df.ORDER.index("S3.2"):df.ORDER.index("S8.1")]:
            rc, out = flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
            self.assertEqual(rc, 0, out)
        rc, out = flow("brief", "--dir", self.work)                      # the right-size stage is where improving belongs
        self.assertIn("NEXT   S8.1", out)
        self.assertIn("This is the stage for improving", out)
        self.assertIn("improve IDD (minimize)", out)
        self.assertNotIn("a better one is the work of S8", out)

    def test_stop_unlocked_by_user_decision(self):
        """`decide` needs a new user message after STOP, caps at 2 per gate, and logs to section 5f."""
        flow("init", "--dir", self.work, "--cell", "c")
        for _ in range(2 * df.STALL_TURNS):
            rc, out = flow("brief", "--turn", "--dir", self.work)
        self.assertIn("STOP: S1.1", out)
        self.assertIn("design_flow.py decide --gate S1.1 --user", out)
        # model cannot self-unlock in the same turn that entered STOP
        rc, same_turn = flow("decide", "--gate", "S1.1", "--user", "option 2: spend 20% more current", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("entered STOP in this turn", same_turn)
        flow("note", "user chose option 2", "--dir", self.work)          # a plain note does not unlock STOP
        # User replies in the next message (even after a zero-tool STOP turn: `--prompt` without `--turn`)
        _, out = flow("brief", "--prompt", "--dir", self.work)
        self.assertIn("STOP: S1.1", out)

        rc, out = flow("decide", "--gate", "S1.1", "--user", "option 2: spend 20% more current", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("STOP:", out)
        self.assertNotIn("STALLED:", out)
        self.assertIn("USER DECIDED: option 2: spend 20% more current", out)
        # a later `note` does not erase the recorded user decision (stored in section 5f and shown by `status`)
        flow("note", "running transient check", "--dir", self.work)
        _, brief_out = flow("brief", "--dir", self.work)
        self.assertNotIn("STOP:", brief_out)
        self.assertIn("USER DECIDED: option 2: spend 20% more current", brief_out)
        _, status_out = flow("status", "--dir", self.work)
        self.assertIn("User decisions: S1.1 -> option 2: spend 20% more current", status_out)
        # cannot call `decide` a second time in the same turn even with reworded text
        rc, same2 = flow("decide", "--gate", "S1.1", "--user", "option 3: change topology", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("already recorded in this turn", same2)

        # Second STOP + user reply -> decide #2 allowed; third STOP + user reply -> decide #3 refused (cap = 2)
        for _ in range(2 * df.STALL_TURNS):
            flow("brief", "--turn", "--dir", self.work)
        flow("brief", "--prompt", "--dir", self.work)
        rc, out = flow("decide", "--gate", "S1.1", "--user", "option 3: change load definition", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        for _ in range(2 * df.STALL_TURNS):
            flow("brief", "--turn", "--dir", self.work)
        flow("brief", "--prompt", "--dir", self.work)
        rc, third = flow("decide", "--gate", "S1.1", "--user", "option 4: another try", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("2 user decisions were already used on S1.1", third)

        sub = os.path.join(self.work, "sub")                             # subfolder scripts also count toward stall/stop
        os.makedirs(sub, exist_ok=True)
        rc, out = flow("reopen", "S1.1", "--reason", "user relaxed gain limit", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("STOP:", out)                                   # reopen starts a fresh budget
        future = time.time() + 120
        for k in range(2 * df.STALL_SCRIPTS):
            p = os.path.join(sub, f"try{k}.py")
            open(p, "w").close()
            os.utime(p, (future, future))
        _, out = flow("brief", "--dir", self.work)
        self.assertIn("STOP: S1.1", out)

    def test_turn_hook_and_tracker_agree(self):
        """Contract check between the OpenCode plugin and design_flow.py (plus live Node execution when Node >= 22.6 is present)."""
        plugin_path = os.path.normpath(os.path.join(SKILLS, "..", "integrations", "opencode", "design-flow", "index.ts"))
        plugin = read(plugin_path)
        self.assertIn('id: "design-flow"', plugin)
        self.assertIn('[tracker, "brief", ...(prompt ? ["--prompt"] : []), ...(turn ? ["--turn"] : []), "--dir", folder]', plugin)
        self.assertNotIn("toTimeString", plugin)                         # deterministic block, no clock string in prompt
        self.assertIn("inDesignTree(s.folder, full)", plugin)            # subfolder scripts also guarded at STOP
        self.assertIn("ranTracker(e.tool, e.input)", plugin)             # grep design_flow does not reset DRIFT
        self.assertIn("ROOT_DESIGN_TOKEN", plugin)                       # root state file ignores unrelated tools
        self.assertIn("OTHER  Other design(s) here:", plugin)            # multi-design workspace notice
        m_cmds = re.search(r"design_flow\\\.py.*?\((init\|[a-z|]+)\)", plugin)
        self.assertIsNotNone(m_cmds)
        _, top_help = flow("-h")
        real_subs = set(re.search(r"\{([a-z,]+)\}", top_help).group(1).split(","))
        self.assertEqual(set(m_cmds.group(1).split("|")), real_subs)
        rc, out = flow("brief", "-h")
        self.assertEqual(rc, 0)
        for flag in ("--turn", "--prompt", "--dir"):
            self.assertIn(flag, out)
        for word, text in (("STOP: ", df.STOP), ("STALLED: ", df.STALLED)):
            self.assertIn(f"/^{word}/m", plugin)
            self.assertTrue(text.startswith(word))
        for hook in ('ctx.session.hook("prompt"', 'ctx.tool.hook("execute.before"', 'ctx.tool.hook("execute.after"',
                     "ctx.session.instructions.entry.put"):
            self.assertIn(hook, plugin)
        self.assertNotRegex(plugin, r"192\.168|C:\\\\Users|/home/[a-z]")       # nothing of one site in it
        node = shutil.which("node")
        if node:                                                               # when Node >= 22.6 is present, run P1-P5 live
            ver = subprocess.run([node, "-p", "process.versions.node"], capture_output=True, text=True).stdout.strip()
            major, minor = (int(x) for x in (ver.split(".")[:2] if "." in ver else ("0", "0")))
            if (major, minor) >= (22, 6):
                self._verify_plugin_with_node(node, plugin_path)

    def _verify_plugin_with_node(self, node, plugin_path):
        """End-to-end execution of index.ts against real design_flow.py (STOP guard, deterministic block, root token, DRIFT)."""
        proj = os.path.join(self.root, "node_proj")
        skills_dst = os.path.join(proj, ".opencode", "skills", "analog-design-methodology", "scripts")
        os.makedirs(skills_dst, exist_ok=True)
        for fn in ("design_flow.py", "spec_check.py"):
            shutil.copy2(os.path.join(ANA, "scripts", fn), os.path.join(skills_dst, fn))
        shutil.copytree(os.path.join(ANA, "templates"), os.path.join(proj, ".opencode", "skills", "analog-design-methodology", "templates"))
        nm = os.path.join(proj, "node_modules", "@opencode", "plugin")
        os.makedirs(nm, exist_ok=True)
        with open(os.path.join(nm, "package.json"), "w", encoding="utf-8") as fh:
            json.dump({"name": "@opencode/plugin", "type": "module", "main": "index.mjs"}, fh)
        with open(os.path.join(nm, "index.mjs"), "w", encoding="utf-8") as fh:
            fh.write("export const Plugin = { define: (x) => x };\n")
        plug_dst = os.path.join(proj, "plugin.ts")
        shutil.copy2(plugin_path, plug_dst)
        flow("init", "--dir", os.path.join(proj, "blocks", "B"), "--cell", "b")
        flow("init", "--dir", os.path.join(proj, "blocks", "A"), "--cell", "a")
        with open(os.path.join(proj, "AGENTS.md"), "w", encoding="utf-8") as fh:
            fh.write("## Project Context\n- Design state file(s): `blocks/B/design_state.md`\n")
        future = time.time() + 60
        os.utime(os.path.join(proj, "blocks", "A", "design_state.md"), (future, future))
        harness = os.path.join(proj, "run.mjs")
        with open(harness, "w", encoding="utf-8") as fh:
            fh.write("""
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import mod from "./plugin.ts";
const puts = [];
const hooks = {};
const ctx = {
  location: { directory: process.cwd() },
  options: {},
  session: {
    hook: async (n, fn) => { hooks["s:" + n] = fn; },
    instructions: { entry: { put: async (x) => puts.push(x.value), remove: async () => puts.push(null) } },
  },
  tool: { hook: async (n, fn) => { hooks["t:" + n] = fn; } },
};
await mod.setup(ctx);
// AGENTS.md names blocks/B (even though A is newer), lists A in OTHER, omits "replaces any older plan", and second prompt adds no put
await hooks["s:prompt"]({ sessionID: "s1" });
assert.equal(puts.length, 1);
assert.match(puts[0], /newest of 2 designs here \\("blocks[\\\\/]B"\\)/);
assert.doesNotMatch(puts[0], /replaces any older plan/);
assert.match(puts[0], /OTHER  Other design\\(s\\) here: blocks[\\\\/]A/);
await hooks["s:prompt"]({ sessionID: "s1" });
assert.equal(puts.length, 1);
// DRIFT: grep design_flow must not reset the call counter
for (let i = 0; i < 15; i++) await hooks["t:execute.after"]({ sessionID: "s1", tool: "read", input: { path: "blocks/B/design_state.md" } });
await hooks["t:execute.after"]({ sessionID: "s1", tool: "grep", input: { pattern: "design_flow", path: "blocks/B" } });
for (let i = 0; i < 10; i++) await hooks["t:execute.after"]({ sessionID: "s1", tool: "read", input: { path: "blocks/B/design_state.md" } });
assert.match(puts.at(-1), /DRIFT  25 tool calls/);
// reach STOP on blocks/B -> same-turn decide refused -> zero-tool prompt arrives -> decide unlocks -> 3rd decide refused
for (let i = 0; i < 10; i++) {
  await hooks["t:execute.after"]({ sessionID: "s1", tool: "read", input: { path: "blocks/B/design_state.md" } });
  await hooks["s:prompt"]({ sessionID: "s1" });
}
assert.match(puts.at(-1), /^STOP: S1\\.1/m);
await assert.rejects(() => hooks["t:execute.before"]({ sessionID: "s1", tool: "write", input: { path: "blocks/B/try8.py" } }));
await assert.rejects(() => hooks["t:execute.before"]({ sessionID: "s1", tool: "write", input: { path: "blocks/B/sub/try8.py" } }));
const py = process.env.TEST_PYTHON || "python3";
const tracker = path.join(".opencode", "skills", "analog-design-methodology", "scripts", "design_flow.py");
assert.throws(() => execFileSync(py, [tracker, "decide", "--gate", "S1.1", "--user", "self-decided in same turn", "--dir", "blocks/B"]));
await hooks["s:prompt"]({ sessionID: "s1" }); // user's reply after an obedient zero-tool STOP turn
execFileSync(py, [tracker, "decide", "--gate", "S1.1", "--user", "option 2: +20% current", "--dir", "blocks/B"]);
await hooks["t:execute.after"]({ sessionID: "s1", tool: "bash", input: { command: "python design_flow.py decide --gate S1.1 --user x --dir blocks/B" } });
assert.doesNotMatch(puts.at(-1), /^STOP: /m);
await hooks["t:execute.before"]({ sessionID: "s1", tool: "write", input: { path: "blocks/B/try8.py" } });
// root design_state.md + unrelated webfetch must not increment turns
execFileSync(py, [tracker, "init", "--dir", ".", "--cell", "root_c"]);
fs.writeFileSync("AGENTS.md", "## Project Context\\n- Design state file(s): `./design_state.md`\\n");
await hooks["s:prompt"]({ sessionID: "s2" });
const beforeTurns = JSON.parse(fs.readFileSync(".design_flow.json", "utf8")).turns ?? 0;
await hooks["t:execute.after"]({ sessionID: "s2", tool: "webfetch", input: { url: "https://example.com/docs" } });
await hooks["s:prompt"]({ sessionID: "s2" });
const afterTurns = JSON.parse(fs.readFileSync(".design_flow.json", "utf8")).turns ?? 0;
assert.equal(afterTurns, beforeTurns);
// an MCP run_tool call whose args are one string: its --dir still selects the design
await hooks["t:execute.after"]({ sessionID: "s3", tool: "analog_run_tool", input: { tool: "design_flow", args: "next --dir blocks/A" } });
assert.match(puts.at(-1), /the present state of the design in "blocks[\\\\/]A"/);
console.log("NODE_PLUGIN_OK");
""")
        env = dict(os.environ, TEST_PYTHON=sys.executable)
        p = subprocess.run([node, harness], cwd=proj, capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("NODE_PLUGIN_OK", p.stdout)

    def test_gate_reads_the_verdict_of_a_results_csv(self):
        """A table with a FAIL or with missing corners cannot close the sign-off gate, whatever the evidence text says."""
        flow("init", "--dir", self.work, "--cell", "c")
        with open(os.path.join(self.work, "spec.json"), "w", encoding="utf-8") as fh:
            json.dump({"cell": "c", "conditions": ["tt", "ss"], "metrics": [{"name": "GAIN", "unit": "dB", "min": 3}]}, fh)
        path = os.path.join(self.work, "design_state.md")
        table = "| metric | limit | unit | conditions | source (user / ASSUMED) |\n|---|---|---|---|---|\n"
        text = read(path)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace(table, table + "| GAIN | >= 3 | dB | all | user |\n"))
        for gid in df.ORDER[:df.ORDER.index("S7.1") + 1]:
            rc, out = flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
            self.assertEqual(rc, 0, out)
        for name, rows, word in (("fail.csv", "GAIN,tt,3.5\nGAIN,ss,2.1\n", "FAIL"), ("half.csv", "GAIN,tt,3.5\n", "INCOMPLETE")):
            with open(os.path.join(self.work, name), "w", encoding="utf-8") as fh:
                fh.write("metric,condition,value\n" + rows)
            rc, out = flow("gate", "S7.2", "--evidence", f"all corners pass, see {name}", "--dir", self.work)
            self.assertEqual(rc, 1, out)
            self.assertIn(f"spec_check.py says {word}", out)
        with open(os.path.join(self.work, "ok.csv"), "w", encoding="utf-8") as fh:
            fh.write("metric,condition,value\nGAIN,tt,3.5\nGAIN,ss,3.4\n")
        # ok.csv followed by fail.csv must still be rejected (every CSV is checked)
        rc, out = flow("gate", "S7.2", "--evidence", "ok.csv and fail.csv", "--dir", self.work)
        self.assertEqual(rc, 1, out)
        self.assertIn("spec_check.py says FAIL for fail.csv", out)
        # corners split across two CSVs — failing second CSV reports FAIL on that CSV, passing pair merges to PASS
        with open(os.path.join(self.work, "ss_fail.csv"), "w", encoding="utf-8") as fh:
            fh.write("metric,condition,value\nGAIN,ss,2.1\n")
        rc, out = flow("gate", "S7.2", "--evidence", "half.csv and ss_fail.csv", "--dir", self.work)
        self.assertEqual(rc, 1, out)
        self.assertIn("spec_check.py says FAIL for ss_fail.csv", out)
        with open(os.path.join(self.work, "ss_ok.csv"), "w", encoding="utf-8") as fh:
            fh.write("metric,condition,value\nGAIN,ss,3.4\n")
        rc, out = flow("gate", "S7.2", "--evidence", "half.csv and ss_ok.csv", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertIn("Closed S7.2. (spec_check.py on half.csv + ss_ok.csv: PASS)", out)
        # evidence with no local CSV prints a reminder note
        flow("reopen", "S7.2", "--reason", "check remote-only evidence note", "--dir", self.work)
        rc, out = flow("gate", "S7.2", "--evidence", "worst case 3.4 dB in /home/u/sim/ok.csv", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertIn("NOTE   no local results CSV in --evidence", out)

    def test_new_scripts_without_closing_the_gate_are_stalled(self):
        flow("init", "--dir", self.work, "--cell", "c")
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("STALLED", out)
        future = time.time() + 120
        for k in range(df.STALL_SCRIPTS):
            p = os.path.join(self.work, f"opt{k}.py")
            open(p, "w").close()
            os.utime(p, (future, future))
        rc, out = flow("next", "--dir", self.work)
        self.assertIn(f"{df.STALL_SCRIPTS} new script(s) since then", out)

    def test_limit_claim_needs_reviewed_assumptions(self):
        flow("init", "--dir", self.work, "--cell", "c")
        flow("note", "physical frontier proven: the peak cannot reach the target", "--dir", self.work)
        rc, out = flow("next", "--dir", self.work)
        self.assertIn("CLAIM  'Now' states a limit, but '5d. Fixed assumptions' is empty", out)
        path = os.path.join(self.work, "design_state.md")
        text = read(path).replace("| device flavour and L | | | | |", "| device flavour and L | type A, 2x Lmin | matching | Lmin | peak +1.1 dB, gain -3 dB |")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("CLAIM", out)
        flow("note", "sweep 3 running, results in runs/s3", "--dir", self.work)
        self.assertNotIn("CLAIM", flow("next", "--dir", self.work)[1])

    def test_state_path_is_written_into_agents_md_once(self):
        agents = os.path.join(self.root, "AGENTS.md")
        with open(agents, "w", encoding="utf-8", newline="") as fh:
            fh.write("# Guide\r\nrule\r\n\r\n## Project Context\r\n- Target / Writable Library: `my_lib`\r\n"
                     "- Design state file(s) (`<work folder>/design_state.md`, one per design): `<written by design_flow.py init>`\r\n")
        rc, out = flow("init", "--dir", self.work, "--cell", "c")
        self.assertIn("Recorded this state file in the Project Context", out)
        with open(agents, encoding="utf-8", newline="") as fh:
            text = fh.read()
        self.assertIn("one per design): `design/design_state.md`\r\n", text)     # placeholder replaced, line endings kept
        self.assertIn("- Target / Writable Library: `my_lib`\r\n", text)
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("recorded this state file", out)                        # only once
        second = os.path.join(self.root, "other")
        flow("init", "--dir", second, "--cell", "d")
        with open(agents, encoding="utf-8", newline="") as fh:
            text = fh.read()
        self.assertIn("`design/design_state.md`; `other/design_state.md`", text)  # a second design is appended
        self.assertEqual(text.count("design/design_state.md"), 1)

    def test_work_folder_that_holds_agents_md(self):
        """with --dir omitted the work folder is the project folder, where AGENTS.md is."""
        os.makedirs(self.work)
        agents = os.path.join(self.work, "AGENTS.md")
        for wording in ("- Design state file(s) (`<work folder>/design_state.md`, one per design): `<written by design_flow.py init>`",
                        "- 設計進度檔（每顆設計一份 `design_state.md`）：`<written by design_flow.py init>`"):
            with open(agents, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("# Guide\n\n## Project Context\n" + wording + "\n")
            p = subprocess.run([sys.executable, os.path.join(ANA, "scripts", "design_flow.py"), "init", "--cell", "c"],
                               capture_output=True, cwd=self.work, **UTF8)
            self.assertIn("Recorded this state file in the Project Context", p.stdout, p.stderr)
            self.assertIn("`./design_state.md`", read(agents))
            before = read(agents)
            flow("next", "--dir", self.work)
            self.assertEqual(read(agents), before)                               # written once
        sub = os.path.join(self.work, "blk")
        flow("init", "--dir", sub, "--cell", "d")
        self.assertIn("`./design_state.md`; `blk/design_state.md`", read(agents))

    def test_reopen_lists_skipped_gates_and_can_reopen_one(self):
        """a gate skipped for a reason that a spec change removed must not stay hidden."""
        flow("init", "--dir", self.work, "--cell", "c")
        for gid in df.ORDER:
            if gid == "S7.3":
                flow("skip", gid, "--reason", "no matching-sensitive spec", "--dir", self.work)
            else:
                flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
        rc, out = flow("reopen", "S1.2", "--reason", "offset limit added", "--dir", self.work)
        self.assertIn("CHECK  still NOT RUN: S7.3 (no matching-sensitive spec)", out)
        self.assertIn("design_flow.py reopen <that ID>", out)
        self.assertIn("- [~] S7.3", read(os.path.join(self.work, "design_state.md")))   # not reopened silently
        rc, out = flow("reopen", "S7.3", "--reason", "offset limit added", "--dir", self.work)
        self.assertIn("Reopened: S7.3", out)
        self.assertNotIn("CHECK", out)
        self.assertIn("- [ ] S7.3", read(os.path.join(self.work, "design_state.md")))

    def test_state_file_in_the_code_page_of_the_machine(self):
        """PowerShell 5.1 `Set-Content` rewrites the file in the ANSI code page."""
        flow("init", "--dir", self.work, "--cell", "c")
        path = os.path.join(self.work, "design_state.md")
        enc = "mbcs" if os.name == "nt" else "latin-1"
        word = next((w for w in ("狀態測試", "é–ß", "ÿ") if self.encodes(w, enc)), None)
        if word is None:
            self.skipTest("no test text for the code page of this machine")
        text = read(path) + f"\nnote {word}\n"
        with open(path, "wb") as fh:
            fh.write(text.encode(enc, errors="replace"))
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("Traceback", out)
        if os.name == "nt":
            self.assertEqual(rc, 0, out)
            self.assertIn("was not UTF-8", out)
            self.assertIn("NEXT   S1.1", out)
            self.assertIn(f"note {word}", read(path))                            # converted, text kept
            self.assertNotIn("was not UTF-8", flow("next", "--dir", self.work)[1])
            with open(path + ".bak", "rb") as fh:
                self.assertEqual(fh.read(), text.encode(enc, errors="replace"))  # the bytes as they were are kept
        with open(path, "wb") as fh:
            fh.write(b"# x\n\xff\xfe\x00\x81\n" if os.name != "nt" else b"\x81\xff\xff\x81 \xfe\xff")
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("Traceback", out)

    def test_state_file_in_utf16(self):
        """PowerShell 5.1 `Out-File` and `>` write UTF-16. On a single-byte code page every byte of it decodes, so
        reading it with the code page would rewrite the file as text with NUL characters between the letters."""
        flow("init", "--dir", self.work, "--cell", "c")
        path = os.path.join(self.work, "design_state.md")
        text = read(path) + "\nnote 狀態 ok\n"
        for data in (text.encode("utf-16"), b"\xfe\xff" + text.encode("utf-16-be"), text.encode("utf-16-le")):   # the last: no mark
            with open(path, "wb") as fh:
                fh.write(data)
            rc, out = flow("next", "--dir", self.work)
            self.assertEqual(rc, 0, out)
            self.assertIn("read as UTF-16", out)
            self.assertIn("NEXT   S1.1", out)
            self.assertIn("note 狀態 ok", read(path))
            self.assertNotIn("\x00", read(path))
            with open(path + ".bak", "rb") as fh:
                self.assertEqual(fh.read(), data)
        with open(path, "wb") as fh:                                             # bytes that are no text at all: refused, not rewritten
            fh.write(b"\x00\x01\x02\xd8\x00\xd8\x00\x00garbage")
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("Traceback", out)
        self.assertIn("is not UTF-8 text", out)
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), b"\x00\x01\x02\xd8\x00\xd8\x00\x00garbage")

    @staticmethod
    def encodes(text, enc):
        try:
            raw = text.encode(enc)
        except (UnicodeEncodeError, LookupError):
            return False
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            return True
        return False

    def test_limits_nobody_confirmed_cannot_pass_as_confirmed(self):
        """Regression: a model wrote its own limits into spec.json and reported PASS against them.
        Limits differ per user and project: each one is either the user's or a proposal that is asked about."""
        flow("init", "--dir", self.work, "--cell", "c")
        example = json.loads(read(os.path.join(ANA, "templates", "spec_example.json")))
        self.assertIn("not requirements", example["_note"])                     # the example is a format, not a spec
        with open(os.path.join(self.work, "spec.json"), "w", encoding="utf-8") as fh:
            json.dump({"cell": "c", "conditions": ["tt"], "metrics": [
                {"name": "M1", "unit": "x", "min": 1}, {"name": "M2", "unit": "x", "max": 2}, {"name": "COST", "objective": "minimize"}]}, fh)
        for gid in ("S1.1", "S1.2", "S1.3"):
            flow("gate", gid, "--evidence", f"proof for {gid}: measured ok", "--dir", self.work)
        rc, out = flow("next", "--dir", self.work)
        self.assertIn("ASK    spec.json has 2 limit(s), but section '1. Spec summary' names the source of only 0", out)
        rc, out = flow("gate", "S1.4", "--evidence", "limits look reasonable", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("Every limit is the user's decision", out)

        path = os.path.join(self.work, "design_state.md")
        table = "| metric | limit | unit | conditions | source (user / ASSUMED) |\n|---|---|---|---|---|\n"
        rows = "| M1 | >= 1 | x | all | user |\n| M2 | <= 2 | x | all | ASSUMED (card value) |\n"
        text = read(path)
        self.assertIn(table, text)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace(table, table + rows))
        rc, out = flow("next", "--dir", self.work)
        self.assertNotIn("names the source of only", out)
        self.assertIn("ASK    1 spec row(s) are ASSUMED", out)                   # a proposal is allowed, and it is asked about
        self.assertIn("what the block is used for", out)                         # how to ask: options and the use of the block
        rc, out = flow("skip", "S1.4", "--reason", "the user said: go on without confirming, a trial design", "--dir", self.work)
        rc, out = flow("next", "--dir", self.work)                               # asked once and left out: not asked every turn
        self.assertNotIn("ASK    ", out)
        self.assertIn("REPORT S1.4 is NOT RUN: some limits are not confirmed by the user. Do not ask again", out)
        rc, out = flow("gate", "S1.4", "--evidence", "user chose option 1 for M2 and power first", "--dir", self.work)
        self.assertIn("Closed S1.4", out)
        self.assertNotIn("ASK    ", out)                                         # answered: the question is over
        self.assertNotIn("REPORT S1.4", out)

    def test_rule_exception_is_written_down_and_shown(self):
        """'say which rule does not fit' is lost at the next compaction; a row in the state file is not."""
        flow("init", "--dir", self.work, "--cell", "c")
        rc, out = flow("exception", "--rule", "S4.4 DC operating point", "--why", "ring oscillator: no DC point",
                       "--instead", "start-up and amplitude from a transient", "--dir", self.work)
        self.assertEqual(rc, 0, out)
        self.assertIn("Recorded rule exception #1", out)
        self.assertIn("| S4.4 DC operating point | ring oscillator: no DC point | start-up and amplitude from a transient |",
                      read(os.path.join(self.work, "design_state.md")))
        rc, out = flow("next", "--dir", self.work)
        self.assertIn("EXCEPT 1 rule exception(s) on record", out)
        self.assertIn("S4.4 DC operating point -> start-up and amplitude from a transient", out)
        rc, out = flow("status", "--dir", self.work)
        self.assertIn("Rule exceptions: S4.4 DC operating point (ring oscillator: no DC point) -> start-up and amplitude", out)
        rc, out = flow("exception", "--rule", "x", "--why", "y", "--instead", "z", "--dir", self.work)
        self.assertEqual(rc, 1)                                                   # an empty excuse is not an exception

        old = os.path.join(self.root, "old")                                     # a state file from before this section existed
        flow("init", "--dir", old, "--cell", "d")
        path = os.path.join(old, "design_state.md")
        text = read(path)
        start = text.index("## 5e. Rule exceptions")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text[:start] + text[text.index("## 6. Latest"):])
        flow("exception", "--rule", "mismatch run", "--why", "digital block only", "--instead", "skipped S7.3", "--dir", old)
        text = read(path)
        self.assertLess(text.index("## 5e. Rule exceptions"), text.index("## 6. Latest"))
        self.assertIn("| mismatch run | digital block only | skipped S7.3 |", text)

    def test_evidence_file_on_the_simulation_host(self):
        """the message must say what to do with a result that is not on this machine."""
        flow("init", "--dir", self.work, "--cell", "c")
        rc, out = flow("gate", "S1.1", "--evidence", "table in simulation/tb_x/corners17.json, 17 rows", "--dir", self.work)
        self.assertEqual(rc, 1)
        self.assertIn("evidence file not found on this machine: simulation/tb_x/corners17.json", out)
        self.assertIn("starts with /", out)
        rc, out = flow("gate", "S1.1", "--evidence", "table in /home/u/simulation/tb_x/corners17.json, 17 rows", "--dir", self.work)
        self.assertIn("Closed S1.1", out)

    def test_no_agents_md_and_lost_created_line(self):
        rc, out = flow("init", "--dir", self.work, "--cell", "c")
        self.assertIn("No AGENTS.md with a 'Design state file(s)' line in or above this folder", out)
        legacy = os.path.join(self.work, "old_sweep.py")
        open(legacy, "w").close()
        past = time.time() - 86400
        os.utime(legacy, (past, past))
        path = os.path.join(self.work, "design_state.md")
        text = "\n".join(ln for ln in read(path).split("\n") if not ln.startswith("- State created"))
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)                                                       # the line was removed by a hand edit
        rc, out = flow("next", "--dir", self.work)
        self.assertIn("older than this design state and not listed in '8. Active files': legacy", out)
        self.assertTrue(os.path.isfile(os.path.join(self.work, df.SIDE)))


class FakeClient:
    """Answers the three SKILL calls of setup_maestro_corners: write, ddGetObj, read-back."""

    def __init__(self, stored, bare=()):
        self.stored = stored
        self.bare = list(bare)          # enabled corners already in the view that have no model files of their own
        self.calls = []

    def execute_skill(self, code, timeout=None):
        self.calls.append(code)
        if "axlPutCorner" in code:
            if self.bare and "bare = setof(" in code:                # the SKILL stops before it changes anything
                return SimpleNamespace(output='("stopped" (' + " ".join(f'"{n}"' for n in self.bare) + "))", errors=[], warnings=[])
            return SimpleNamespace(output='("((\\"/pdk/models.scs\\" \\"corner_tt\\"))" ("old_corner"))', errors=[], warnings=[])
        if code.startswith("ddGetObj"):
            return SimpleNamespace(output="dd:0x1", errors=[], warnings=[])
        corners = " ".join(
            "(" + f'"{n}" (' + " ".join(f'("{k}" "{v}")' for k, v in e["vars"].items()) + ") ("
            + " ".join(f'("{f}" "{s}")' for f, s in e["models"]) + f') "{e["state"]}")'
            for n, e in self.stored.items())
        return SimpleNamespace(output=f'(("T") (("VDD" "1.0")) ({corners}) "off")', errors=[], warnings=[])


class TestMaestroCorners(unittest.TestCase):
    MATRIX = {
        "tt_vnom_85": {"temp": 85, "params": {"VDD": "1.00"}, "add_include": ['include "/pdk/m.scs" section=mos_tt', 'include "/pdk/m.scs" section=res_tt']},
        "sf_vlow_m40": {"temp": -40, "params": {"VDD": "0.9"}, "add_include": ['include "/pdk/m.scs" section=mos_sf', 'include "/pdk/m.scs" section=res_tt']},
    }

    def stored(self, **change):
        out = {
            "tt_vnom_85": {"vars": {"temperature": "85", "VDD": "1.0"}, "models": [("/pdk/m.scs", "mos_tt"), ("/pdk/m.scs", "res_tt")], "state": "on"},
            "sf_vlow_m40": {"vars": {"temperature": "-40", "VDD": "0.9"}, "models": [("/pdk/m.scs", "mos_sf"), ("/pdk/m.scs", "res_tt")], "state": "off"},
        }
        for name, patch in change.items():
            out[name].update(patch)
        return out

    def test_model_list_forms(self):
        self.assertEqual(vb.corner_models({"add_include": ['include "/a/b.scs" section=ss', 'include "/a/c.scs"']}), [("/a/b.scs", "ss"), ("/a/c.scs", "")])
        self.assertEqual(vb.corner_models({"section": "corner_ff"}, "/pdk/models.scs"), [("/pdk/models.scs", "corner_ff")])
        self.assertEqual(vb.corner_models({"models": [["/x.scs", "tt"]]}), [("/x.scs", "tt")])
        with self.assertRaises(ValueError):
            vb.corner_models({"section": "corner_ff"})

    def test_skill_text_and_readback(self):
        c = FakeClient(self.stored())
        out = vb.setup_maestro_corners(c, "LIB", "tb_x", "T", self.MATRIX, enabled=["tt_vnom_85"])
        code = c.calls[0]
        self.assertIn('maeOpenSetup("LIB" "tb_x" "maestro" ?mode "a")', code)
        self.assertIn('axlPutVar(ch "temperature" "-40")', code)                 # per-corner simulator temperature
        self.assertIn('axlPutVar(ch "VDD" "0.9")', code)
        self.assertIn('axlPutModel(ch "m.scs:2")', code)                         # unique tag for the second section of one file
        self.assertIn('axlSetModelSection(mh "mos_sf")', code)
        self.assertIn("axlRemoveElement(mh)", code)                              # an old model list of the corner is replaced
        self.assertIn("axlSetNominalCornerEnabled(sdb nil)", code)
        self.assertIn('list("modelFiles" nil)', code)                            # no second model set from the test itself
        self.assertIn("maeCloseSession(?session sess ?forceClose t)", code)      # closed after an error too
        self.assertLess(code.index("errset(progn("), code.index("maeCloseSession"))
        self.assertNotIn("foreach(n others", code)                               # other corners untouched by default
        self.assertEqual(out["enabled"], ["tt_vnom_85"])
        self.assertEqual(out["other_corners"], ["old_corner"])
        self.assertTrue(out["test_models_cleared"])
        self.assertFalse(out["nominal_enabled"])

        info = vb.read_maestro_corners_and_vars(c, "LIB", "tb_x")
        self.assertEqual(info["corner_models"]["sf_vlow_m40"], [("/pdk/m.scs", "mos_sf"), ("/pdk/m.scs", "res_tt")])
        self.assertEqual(info["corner_enabled"], {"tt_vnom_85": True, "sf_vlow_m40": False})

    def test_options_and_wrong_readback(self):
        c = FakeClient(self.stored(sf_vlow_m40={"state": "on"}))
        vb.setup_maestro_corners(c, "LIB", "tb_x", "T", self.MATRIX, clear_test_models=False, disable_nominal=False, disable_others=True)
        self.assertNotIn('list("modelFiles" nil)', c.calls[0])
        self.assertNotIn("axlSetNominalCornerEnabled", c.calls[0])
        self.assertIn("foreach(n others axlSetEnabled(axlGetCorner(sdb n) nil))", c.calls[0])

        wrong_temp = FakeClient(self.stored(sf_vlow_m40={"vars": {"temperature": "27", "VDD": "0.9"}, "state": "on"}))
        with self.assertRaises(RuntimeError) as ctx:
            vb.setup_maestro_corners(wrong_temp, "LIB", "tb_x", "T", self.MATRIX)
        self.assertIn("sf_vlow_m40.temperature: asked -40, stored '27'", str(ctx.exception))
        wrong_model = FakeClient(self.stored(sf_vlow_m40={"models": [("/pdk/m.scs", "mos_tt")], "state": "on"}))
        with self.assertRaises(RuntimeError) as ctx:
            vb.setup_maestro_corners(wrong_model, "LIB", "tb_x", "T", self.MATRIX)
        self.assertIn("models stored", str(ctx.exception))
        with self.assertRaises(ValueError):
            vb.setup_maestro_corners(FakeClient(self.stored()), "LIB", "tb_x", "T", self.MATRIX, enabled=["nope"])
        with self.assertRaises(ValueError):
            vb.setup_maestro_corners(FakeClient(self.stored()), "LIB", "tb_x", "T", {})

    def test_other_enabled_corner_without_models_stops_the_write(self):
        """clearing the model files of the test would leave such a corner without any model."""
        c = FakeClient(self.stored(), bare=["user_fast"])
        with self.assertRaises(RuntimeError) as ctx:
            vb.setup_maestro_corners(c, "LIB", "tb_x", "T", self.MATRIX)
        msg = str(ctx.exception)
        self.assertIn("nothing was written", msg)
        self.assertIn("user_fast", msg)
        for way_out in ("--disable-others", "--keep-test-models"):
            self.assertIn(way_out, msg)
        self.assertEqual(len(c.calls), 1)                                        # no read-back: nothing to compare
        code = c.calls[0]
        self.assertLess(code.index("bare = setof("), code.index('list("modelFiles" nil)'))    # checked before anything is cleared
        self.assertLess(code.index('list("stopped" bare)'), code.index("maeSaveSetup"))
        self.assertIn("axlGetEnabled(oc) && !exists(mn cadr(axlGetModels(oc)) axlGetEnabled(axlGetModel(oc mn)))", code)

        for kw in ({"disable_others": True}, {"clear_test_models": False, "disable_nominal": False}):   # the two ways out
            c = FakeClient(self.stored(), bare=["user_fast"])
            vb.setup_maestro_corners(c, "LIB", "tb_x", "T", self.MATRIX, enabled=["tt_vnom_85"], **kw)
            self.assertIn("bare = nil", c.calls[0])
        with self.assertRaises(ValueError) as ctx:                               # Nominal has no models once the test has none
            vb.setup_maestro_corners(FakeClient(self.stored()), "LIB", "tb_x", "T", self.MATRIX, disable_nominal=False)
        self.assertIn("Nominal", str(ctx.exception))

    def test_cli_help(self):
        p = subprocess.run([sys.executable, os.path.join(SIM, "maestro_corners.py"), "-h"], capture_output=True, **UTF8)
        self.assertEqual(p.returncode, 0, p.stderr)
        for flag in ("--matrix", "--show", "--enable", "--disable-others", "--model-file"):
            self.assertIn(flag, p.stdout)


if __name__ == "__main__":
    unittest.main()
