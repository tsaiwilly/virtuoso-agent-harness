"""vbsetup window: layout, button state, the dialogs, the password rule and the gui subcommand.

Tests that need a display skip when Tk cannot start; the static scans and the subcommand test always run.
"""
from __future__ import annotations

import ast
import functools
import gc
import inspect
import io
import json
import os
import re
import string
import subprocess
import sys
import threading
import time
import types
import unittest
import weakref
from pathlib import Path
from unittest import mock

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, FakeUi, temp_home

from vbsetup import cli, flows, gui_tasks
from vbsetup.core import bridge as B
from vbsetup.core import envfile, kit, paths, prereq, starters
from vbsetup.core import sshsetup as S
from vbsetup.core.messages import LANGS, Msg, load_catalog, render
from vbsetup.core.runner import Result

try:
    import tkinter as tk
except ImportError:          # no tkinter at all: the display tests skip, the static ones still run
    tk = None
if tk is not None:
    from tkinter import font as tkfont
    from tkinter import ttk

    from vbsetup import gui, gui_dialogs

WAIT = 15.0
HOST, USER = "eda.example.com", "alice"
PW = "pw-Secr3t!"
KEYB64 = "dmItdGVzdC1ob3N0LWtleS1ieXRlcy0wMTIzNDU2Nzg5"
KH_OUT = "# Host eda.example.com found: line 1\neda.example.com ssh-rsa " + KEYB64 + "\n"
PUB = "ssh-rsa AAAAB3Nza-test alice@eda.example.com"
OK = Result(0, "", "")
PROBE = (lambda a: a[:2] == [sys.executable, "-c"], OK)     # prereq import probes
BASE_ENV = "# mine\nVB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n"
V2_BLOCK = ("\n# profile: v2\nVB_REMOTE_HOST_v2=eda.example.com\nVB_REMOTE_USER_v2=alice\n"
            "VB_REMOTE_PORT_v2=65076\nVB_LOCAL_PORT_v2=65077\n")
VBSETUP = Path(vbsetup_fakes.INSTALLER) / "vbsetup"
GUI_FILES = (VBSETUP / "gui.py", VBSETUP / "gui_dialogs.py", VBSETUP / "gui_tasks.py")
TRANSLATORS = {"t", "render", "rendered"}
CODE_RE = re.compile(r"\A[a-z][a-z_]*\.[a-z][a-z0-9_]*\Z")
FLOW_BUTTONS = ["check", "connect", "doctor", "eval", "install_bridge", "install_skills", "profile_add", "rules",
                "start", "status", "stop", "test_ssh", "vnc"]
NOVNC_OUT = ("NOVNC_READY http://127.0.0.1:6080/vnc.html?autoconnect=true&resize=scale "
             "(pid=4242, target=eda.example.com:5912)")


def en(code, **params):
    return load_catalog("en")[code].format(**params)


def zh(code, **params):
    return load_catalog("zh-TW")[code].format(**params)


# Tk on macOS can hang in update() while the root window is withdrawn, so there the test windows stay on screen.
HIDE_ROOT = sys.platform != "darwin"


def new_root():
    if tk is None:
        raise unittest.SkipTest("tkinter is not available")
    try:
        return tk.Tk()
    except tk.TclError as exc:
        raise unittest.SkipTest("no display: %s" % exc)


def widget_texts(widget):
    """Every text a widget tree shows or holds: labels, entries, text boxes."""
    out = []
    for child in widget.winfo_children():
        out.extend(widget_texts(child))
    try:
        out.append(str(widget.cget("text")))
    except (tk.TclError, ValueError):
        pass
    if isinstance(widget, tk.Entry):
        out.append(widget.get())
    if isinstance(widget, tk.Text):
        out.append(widget.get("1.0", "end"))
    return out


def holds_window(value, depth=0):
    """Whether value reaches the window (an App, a Tk widget or a Tk variable) through a few levels of tuples,
    lists, partials, bound methods and closures."""
    if isinstance(value, (gui.App, tk.Misc, tk.Variable)):
        return True
    if depth >= 4:
        return False
    if isinstance(value, (list, tuple)):
        inner = list(value)
    elif isinstance(value, functools.partial):
        inner = [value.func, *value.args, *value.keywords.values()]
    elif inspect.ismethod(value):
        inner = [value.__self__, value.__func__]
    else:
        inner = [cell.cell_contents for cell in (getattr(value, "__closure__", None) or ())]
    return any(holds_window(item, depth + 1) for item in inner)


def deep_text(value, skip, depth=0):
    """Strings reachable from value (a few levels into objects); Tk variables give their value."""
    if any(value is s for s in skip):
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, tk.Variable):
        return str(value.get())
    if isinstance(value, tk.Misc):
        return ""                      # widgets: covered by widget_texts
    if isinstance(value, dict):
        return " ".join(deep_text(k, skip, depth) + " " + deep_text(v, skip, depth) for k, v in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return " ".join(deep_text(v, skip, depth) for v in value)
    if depth < 3 and hasattr(value, "__dict__") and not isinstance(value, type):
        return repr(value) + " " + deep_text(vars(value), skip, depth + 1)
    return repr(value)


# --- static checks: always run ----------------------------------------------------------------------------------

def _call_name(node):
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _translated(node):
    return isinstance(node, ast.Call) and _call_name(node) in TRANSLATORS


class StaticTests(unittest.TestCase):
    def test_no_hardcoded_labels(self):
        en_cat, zh_cat = load_catalog("en"), load_catalog("zh-TW")
        checked, codes, bad = 0, set(), []
        for path in GUI_FILES:
            self.assertTrue(path.is_file(), path)
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and CODE_RE.match(node.value):
                    codes.add(node.value)
                if not isinstance(node, ast.Call):
                    continue
                name = _call_name(node)
                if name in ("t", "Msg") and node.args and isinstance(node.args[0], ast.Constant):
                    codes.add(node.args[0].value)
                shown = [kw.value for kw in node.keywords if kw.arg in ("text", "title", "message", "detail")]
                if name == "title" and isinstance(node.func, ast.Attribute):
                    shown += node.args
                f = node.func
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "messagebox":
                    shown += node.args
                for value in shown:
                    checked += 1
                    if not _translated(value):
                        bad.append("%s:%d %s" % (path.name, value.lineno, ast.dump(value)[:80]))
        self.assertEqual(bad, [])
        self.assertGreaterEqual(checked, 20)            # the scan saw the labels, buttons and dialogs
        self.assertEqual(sorted(c for c in codes if c not in en_cat), [])
        self.assertEqual(sorted(c for c in codes if c not in zh_cat), [])
        self.assertIn("gui.title", codes)

    def test_only_the_window_modules_import_tkinter(self):
        importers = set()
        for path in VBSETUP.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                if any(n.split(".")[0] in ("tkinter", "_tkinter") for n in names):
                    importers.add(path.relative_to(VBSETUP).as_posix())
        self.assertEqual(importers, {"gui.py", "gui_dialogs.py"})

    def test_vnc_display_wording_in_zh_tw(self):
        """The VNC display is 顯示編號; 通道 is the SSH tunnel elsewhere in the same catalog."""
        cat = load_catalog("zh-TW")
        for code in ("gui.vnc_bad_target", "gui.vnc_label", "gui.vnc_need_target"):
            self.assertIn("主機:顯示編號", cat[code], code)
            self.assertNotIn("通道", cat[code], code)


# --- the gui subcommand: always runs --------------------------------------------------------------------------

class GuiCommandTests(unittest.TestCase):
    def setUp(self):
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        env = mock.patch.dict(os.environ, {"VBSETUP_LANG": "en"})
        env.start()
        self.addCleanup(env.stop)
        for patch in (mock.patch.object(prereq.shutil, "which", side_effect=lambda n: "/usr/bin/" + n),
                      mock.patch.object(prereq, "os_release", return_value={"ID": "ubuntu", "ID_LIKE": "debian"})):
            patch.start()
            self.addCleanup(patch.stop)

    def run_cli(self, *argv, runner):
        out = io.StringIO()
        code = cli.main(list(argv), runner=runner, stdin=io.StringIO(), stdout=out, nt=False)
        return code, out.getvalue()

    def test_gui_subcommand_without_tkinter(self):
        runner = FakeRunner([(lambda a: a[:2] == [sys.executable, "-c"] and "tkinter" in a[2],
                              Result(1, "", "ModuleNotFoundError: No module named 'tkinter'")), PROBE])
        blocked = {"tkinter": None, "_tkinter": None, "tkinter.ttk": None, "tkinter.messagebox": None}
        with mock.patch.dict(sys.modules, blocked):
            for name in ("vbsetup.gui", "vbsetup.gui_dialogs"):
                sys.modules.pop(name, None)
            code, out = self.run_cli("gui", runner=runner)
        self.assertEqual(code, 1, out)
        self.assertIn(en("prereq.missing", item="tkinter"), out)
        self.assertIn(en("prereq.hint", cmd="sudo apt install openssh-client python3-venv python3-tk"), out)
        self.assertIn(en("gui.use_cli"), out)
        self.assertNotIn("Traceback", out)
        self.assertIn([sys.executable, "-c", "import tkinter"], [c[0] for c in runner.calls])

    def test_gui_subcommand_without_display(self):
        if tk is None:
            self.skipTest("tkinter is not available")
        with mock.patch.object(gui.tk, "Tk", side_effect=tk.TclError("no display name")):
            code, out = self.run_cli("gui", runner=FakeRunner([]))
        self.assertEqual(code, 1, out)
        self.assertIn(en("gui.no_display", detail="no display name"), out)

    def test_help_lists_gui(self):
        code, out = self.run_cli("--help", runner=FakeRunner([]))
        self.assertEqual(code, 0)
        self.assertIn("gui", out)
        self.assertIn(en("help.gui"), out)


# --- the window's own tasks (no tkinter): always run ----------------------------------------------------------------

class TaskTests(unittest.TestCase):
    def setUp(self):
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        self.tool = kit.install_skills_module()

    def test_vnc_address(self):
        good = {"eda.example.com:12": "eda.example.com:5912", "eda.example.com:0": "eda.example.com:5900",
                "eda.example.com:99": "eda.example.com:5999", " eda.example.com:5912 ": "eda.example.com:5912",
                "192.0.2.7:100": "192.0.2.7:100", "eda:65535": "eda:65535", "[::1]:3": "[::1]:5903"}
        for target, address in good.items():
            self.assertEqual(gui_tasks.vnc_address(target), address, target)
        for target in ("eda.example.com", "eda.example.com:", ":12", "eda example.com:12", "-oProxy=x:12",
                       "eda.example.com:65536", "eda.example.com:-1", "eda.example.com:1x", "a/b:12",
                       "[::1:12", "eda.example.com:12 --ensure"):
            with self.assertRaises(flows.BadInput, msg=target) as cm:
                gui_tasks.vnc_address(target)
            self.assertEqual(cm.exception.msg, Msg("gui.vnc_bad_target", "error", {"target": target.strip()}))
        with self.assertRaises(flows.BadInput) as cm:
            gui_tasks.vnc_address("  ")
        self.assertEqual(cm.exception.msg.code, "gui.vnc_need_target")

    def test_start_vnc_runs_the_script_and_shows_its_output(self):
        script = str(kit.vnc_script())
        runner = FakeRunner([(lambda a: a[:2] == [sys.executable, script], Result(0, NOVNC_OUT, ""))])
        ui = FakeUi()
        self.assertEqual(gui_tasks.start_vnc(runner, ui, "eda.example.com:12"), 0)
        self.assertEqual([c[0] for c in runner.calls],
                         [[sys.executable, script, "--target", "eda.example.com:12", "--ensure"]])
        self.assertIn(NOVNC_OUT, ui.raws)
        self.assertEqual(ui.codes(), ["gui.vnc_starting", "gui.vnc_ready"])
        runner = FakeRunner([(lambda a: True, Result(2, "VNC_SETUP_MISSING 1 item(s).", ""))])
        ui = FakeUi()
        self.assertEqual(gui_tasks.start_vnc(runner, ui, "eda.example.com:12"), 1)
        self.assertIn("VNC_SETUP_MISSING 1 item(s).", ui.raws)
        self.assertEqual(ui.emitted[-1], Msg("gui.vnc_failed", "error", {"code": 2}))
        with self.assertRaises(flows.BadInput):                       # checked again before anything runs
            gui_tasks.start_vnc(runner, ui, "-x:12")
        self.assertEqual(len(runner.calls), 1)

    def test_install_skills_plans_asks_then_copies(self):
        dest = self.home / ".claude" / "skills"
        names = [n for n, _ in self.tool.plan_skills(self.tool.SKILLS_SRC, str(dest))]
        ui = FakeUi(confirm=[False])
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "claude", "user", None, False), 1)
        self.assertEqual(ui.kinds(), ["confirm"])
        plan = ui.asked[0][1]
        self.assertEqual(plan[0], Msg("gui.skills_plan", "info", {"count": len(names), "agent": "claude",
                                                                   "path": str(dest)}))
        self.assertEqual([m.params["name"] for m in plan if m.code == "gui.skills_item_new"], names)
        self.assertEqual(plan[-1].code, "gui.skills_others")
        self.assertEqual(ui.codes(), ["cli.declined"])
        self.assertFalse(dest.exists())
        ui = FakeUi(confirm=[True])
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "claude", "user", None, False), 0)
        self.assertTrue((dest / "virtuoso-control" / "SKILL.md").is_file())
        self.assertEqual(ui.codes(), ["gui.skills_done"])
        ui = FakeUi(confirm=[False])                                     # a second time: each one is replaced
        gui_tasks.install_skills(ui, self.tool, "claude", "user", None, False)
        self.assertEqual([m.params["name"] for m in ui.asked[0][1] if m.code == "gui.skills_item_replace"], names)

    def test_install_skills_one_stamp_shown_in_plan_and_done(self):
        proj = self.home / "proj stamp"
        proj.mkdir()
        skills = proj / ".opencode" / "skills"
        hook = proj / ".opencode" / "plugins" / "design-flow"
        (skills / "virtuoso-control").mkdir(parents=True)
        (skills / "virtuoso-control" / "mine.txt").write_text("m", encoding="utf-8")
        hook.mkdir(parents=True)
        (hook / "mine.txt").write_text("h", encoding="utf-8")
        ui = FakeUi(confirm=[True])
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "opencode", "project", str(proj), True), 0)
        plan = ui.asked[0][1]
        plan_backup = [m for m in plan if m.code == "gui.skills_backup_plan"]
        hook_backup = [m for m in plan if m.code == "gui.hook_backup_plan"]
        self.assertEqual(len(plan_backup), 1)
        self.assertEqual(len(hook_backup), 1)
        stamp = plan_backup[0].params["path"].rsplit(os.sep, 1)[1]
        self.assertEqual(plan_backup[0].params["path"], str(skills) + ".backup" + os.sep + stamp)
        self.assertEqual(hook_backup[0].params["path"], str(hook.parent) + ".backup" + os.sep + stamp)
        self.assertEqual(os.listdir(str(skills) + ".backup"), [stamp])      # the stamp the plan showed
        self.assertEqual(os.listdir(str(hook.parent) + ".backup"), [stamp])  # and the hook shares it
        self.assertIn(Msg("gui.skills_backup_done", "ok", {"path": plan_backup[0].params["path"]}), ui.emitted)

    def test_install_skills_fresh_install_names_no_backup(self):
        ui = FakeUi(confirm=[False])
        gui_tasks.install_skills(ui, self.tool, "claude", "user", None, False)
        self.assertNotIn("gui.skills_backup_plan", [m.code for m in ui.asked[0][1]])

    def test_install_skills_failed_move_is_a_plain_message(self):
        dest = self.home / ".claude" / "skills"
        (dest / "virtuoso-control").mkdir(parents=True)
        ui = FakeUi(confirm=[True])
        with mock.patch.object(self.tool.shutil, "move", side_effect=PermissionError("denied by test")):
            self.assertEqual(gui_tasks.install_skills(ui, self.tool, "claude", "user", None, False), 1)
        failed = [m for m in ui.emitted if m.code == "gui.skills_failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].level, "error")
        self.assertEqual(failed[0].params["name"], "virtuoso-control")
        self.assertIn("denied by test", failed[0].params["reason"])
        self.assertNotIn("gui.skills_done", ui.codes())
        self.assertFalse(os.path.exists(str(dest) + ".backup"))

    def test_install_skills_hook_and_refusals(self):
        proj = self.home / "my project"
        proj.mkdir()
        ui = FakeUi(confirm=[True])
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "opencode", "project", str(proj), True), 0)
        target = proj / ".opencode" / "plugins" / "design-flow"
        self.assertIn(Msg("gui.hook_plan_new", "info", {"path": str(target)}), ui.asked[0][1])
        self.assertTrue((target / "index.ts").is_file())
        self.assertTrue(any(str(target) in raw for raw in ui.raws))       # install_hook's own report
        ui = FakeUi(confirm=[False])
        gui_tasks.install_skills(ui, self.tool, "opencode", "project", str(proj), True)
        self.assertIn(Msg("gui.hook_plan_replace", "info", {"path": str(target)}), ui.asked[0][1])
        ui = FakeUi(confirm=[False])
        gui_tasks.install_skills(ui, self.tool, "claude", "project", str(proj), True)
        self.assertIn(Msg("gui.hook_plan_claude"), ui.asked[0][1])
        ui = FakeUi(confirm=[False])
        gui_tasks.install_skills(ui, self.tool, "codex", "user", None, False)          # Codex has a user folder too
        plan = ui.asked[0][1][0]
        self.assertEqual((plan.code, plan.params["agent"], plan.params["path"]),
                         ("gui.skills_plan", "codex", str(self.home / ".agents" / "skills")))
        ui = FakeUi()
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "claude", "project", None, False), 1)
        self.assertEqual((ui.kinds(), ui.codes()), ([], ["gui.need_folder"]))
        ui = FakeUi()
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "claude", "project", str(proj / "nope"), False), 1)
        self.assertEqual((ui.kinds(), ui.codes()), ([], ["gui.folder_missing"]))
        kit_skills = os.path.join(self.tool.SKILLS_SRC, "virtuoso-control")      # .claude/skills inside the kit
        ui = FakeUi()
        self.assertEqual(gui_tasks.install_skills(ui, self.tool, "claude", "project", kit_skills, False), 1)
        self.assertEqual((ui.kinds(), ui.codes()), ([], ["gui.skills_inside_kit"]))

    def test_write_rules_lists_the_files_and_keeps_agents_md(self):
        proj = self.home / "proj"
        proj.mkdir()
        (proj / "AGENTS.md").write_text("my rules", encoding="utf-8")
        ui = FakeUi(confirm=[False])
        self.assertEqual(gui_tasks.write_rules(ui, self.tool, str(proj)), 1)
        self.assertEqual(ui.asked[0][1], [Msg("gui.rules_plan", "info", {"path": str(proj)}),
                                          Msg("gui.rules_agents_save_as"), Msg("gui.rules_claude_new")])
        self.assertEqual(sorted(os.listdir(proj)), ["AGENTS.md"])
        ui = FakeUi(confirm=[True])
        self.assertEqual(gui_tasks.write_rules(ui, self.tool, str(proj)), 0)
        self.assertEqual((proj / "AGENTS.md").read_text(encoding="utf-8"), "my rules")
        self.assertEqual((proj / "AGENTS.new.md").read_bytes(), Path(self.tool.TEMPLATE).read_bytes())
        self.assertEqual(ui.codes(), ["gui.rules_wrote", "gui.rules_wrote", "gui.rules_merge"])
        ui = FakeUi(confirm=[False])
        gui_tasks.write_rules(ui, self.tool, str(proj))
        self.assertEqual(ui.asked[0][1][1:], [Msg("gui.rules_agents_replace_new"), Msg("gui.rules_claude_present")])
        fresh = self.home / "fresh"
        fresh.mkdir()
        (fresh / "CLAUDE.md").write_text("# notes\n", encoding="utf-8")
        ui = FakeUi(confirm=[True])
        self.assertEqual(gui_tasks.write_rules(ui, self.tool, str(fresh)), 0)
        self.assertEqual(ui.asked[0][1][1:], [Msg("gui.rules_agents_new"), Msg("gui.rules_claude_append")])
        self.assertNotIn("gui.rules_merge", ui.codes())
        ui = FakeUi()
        self.assertEqual(gui_tasks.write_rules(ui, self.tool, str(self.home / "nope")), 1)
        self.assertEqual((ui.kinds(), ui.codes()), ([], ["gui.folder_missing"]))

    def test_task_messages_are_in_both_catalogs(self):
        for lang in LANGS:
            cat = load_catalog(lang)
            for code in gui_tasks.RULES_ITEMS.values():
                self.assertIn(code, cat)


# --- the fingerprint dialog without a display ---------------------------------------------------------------------

class FakeWidget:
    """Stands in for every tkinter widget: records options, bindings, the close handler and focus."""

    def __init__(self, *args, **kw):
        self.kw = dict(kw)
        self.binds = {}
        self.protocols = {}
        self.focused = False
        self.destroyed = False

    def bind(self, sequence, fn=None):
        self.binds[sequence] = fn

    def protocol(self, name, fn=None):
        self.protocols[name] = fn

    def focus_set(self):
        self.focused = True

    def destroy(self):
        self.destroyed = True

    def __getattr__(self, name):
        return lambda *a, **k: None


class DialogSetupTests(unittest.TestCase):
    def test_fingerprint_dialog_setup_without_display(self):
        if tk is None:
            self.skipTest("tkinter is not available")
        fake_tk = types.SimpleNamespace(Toplevel=FakeWidget, Text=FakeWidget, TclError=RuntimeError, END="end")
        fake_ttk = types.SimpleNamespace(Frame=FakeWidget, Label=FakeWidget, Button=FakeWidget)
        with mock.patch.multiple(gui_dialogs, tk=fake_tk, ttk=fake_ttk):
            def make():
                return gui_dialogs.FingerprintDialog(None, "en", HOST, ["ssh-rsa SHA256:abc"])
            d = make()
            self.assertEqual(d.no.kw["default"], "active")
            self.assertEqual(d.yes.kw["default"], "normal")
            self.assertTrue(d.no.focused)
            self.assertFalse(d.yes.focused)
            self.assertIs(d.answer, False)
            for key in ("<Return>", "<KP_Enter>", "<Escape>"):
                d = make()
                d.top.binds[key](None)
                self.assertIs(d.answer, False, key)
                self.assertTrue(d.top.destroyed, key)
            d = make()
            d.top.protocols["WM_DELETE_WINDOW"]()
            self.assertIs(d.answer, False)
            self.assertTrue(d.top.destroyed)
            d = make()
            d.no.kw["command"]()
            self.assertIs(d.answer, False)
            d = make()
            d.yes.kw["command"]()
            self.assertIs(d.answer, True)


# --- the window (needs a display) -----------------------------------------------------------------------------

class WindowBase(unittest.TestCase):
    def setUp(self):
        # Tcl objects must be finalized on the thread that made them. Collect here, on the main thread, so a
        # worker thread's garbage collection never meets a window left over from an earlier test.
        gc.collect()
        self.addCleanup(self.collect)            # registered first, so it runs last
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        env = mock.patch.dict(os.environ, {"VBSETUP_LANG": "en"})
        env.start()
        self.addCleanup(env.stop)
        for patch in (mock.patch.object(S, "ssh_tools", return_value=("ssh", "ssh-keygen")),
                      mock.patch.object(prereq.shutil, "which", side_effect=lambda n: "/usr/bin/" + n),
                      mock.patch.object(envfile, "local_port_free", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = new_root()
        self.addCleanup(self.destroy_root)
        if HIDE_ROOT:
            self.root.withdraw()
        self.runner = None
        self.app = None

    def destroy_root(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def collect(self):
        self.app = self.root = self.runner = None
        gc.collect()

    def open(self, runner, lang="en"):
        self.runner = runner
        app = self.app = gui.App(self.root, runner=runner, lang=lang)
        self.addCleanup(app.close)
        self.pump(lambda: not app._running)          # the prerequisite check that runs on open
        return app

    def pump(self, until, timeout=WAIT):
        end = time.monotonic() + timeout
        while not until():
            if time.monotonic() > end:
                self.fail("timed out waiting")
            self.root.update()
            time.sleep(0.01)

    def click(self, key):
        self.app.buttons[key].invoke()
        self.pump(lambda: not self.app._running)

    def text(self):
        return self.app.messages.get("1.0", "end")

    def log_text(self):
        p = paths.log_file()
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def write_env(self, text):
        p = paths.env_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return p

    def client(self):
        """A fake installed bridge client in the default toolkit; returns the CLI path."""
        bd = B.bridge_dir(self.home / "virtuoso-toolkit")
        exe = paths.bridge_exe(bd)
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text("", encoding="utf-8")
        (bd / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
        return exe

    def enabled(self):
        return {k: b.instate(["!disabled"]) for k, b in self.app.buttons.items()}

    def connect_runner(self):
        st = self.st = {"uploaded": 0, "upload": OK}       # set st["upload"] to make the upload fail

        def upload(a):
            st["uploaded"] += 1
            return st["upload"]

        def batch(a):
            ok = st["uploaded"] and st["upload"].code == 0
            return Result(0, "eda\n", "") if ok else Result(255, "", "Permission denied")
        return FakeRunner([
            PROBE,
            (lambda a: "GlobalKnownHostsFile=none" in a, upload),
            (lambda a: a[:2] == ["ssh", "-V"], Result(0, "", "OpenSSH_9.0p1")),
            (lambda a: a[0] == "ssh" and "-G" in a, Result(0, "port 22\nuser alice", "")),
            (lambda a: a[0] == "ssh-keygen" and "-F" in a, Result(0, KH_OUT, "")),
            (lambda a: a[0] == "ssh-keygen", Result(0, PUB, "")),
            (lambda a: a[0] == "ssh" and "BatchMode=yes" in a, batch),
        ])


class WindowTests(WindowBase):
    def test_window_builds_with_fake_runner_and_closes(self):
        app = self.open(FakeRunner([PROBE]))
        self.assertEqual(self.root.title(), en("gui.title"))
        self.assertEqual(sorted(app.buttons), FLOW_BUTTONS)
        # the prerequisite check ran once on open, through the worker, without the tkinter probe
        self.assertEqual([c[0] for c in self.runner.calls], [[sys.executable, "-c", "import venv, ensurepip"]])
        self.assertIn(en("check.ok"), self.text())
        self.assertIn(en("check.ok"), self.log_text())
        self.assertEqual(set(self.enabled().values()), {True})
        self.assertEqual(str(app.password_entry.cget("show")), "*")
        self.assertEqual(len(app.picker.cget("values")), 0)        # no .env: empty picker, editable fields
        self.assertEqual(str(app.host_entry.cget("state")), "normal")
        self.assertEqual(app.port_var.get(), "22")
        app.close()
        self.assertTrue(app.closed)
        self.assertFalse(app.worker.start(lambda ui: 0, print))      # the worker is shut down
        with self.assertRaises(tk.TclError):
            self.root.winfo_exists()
        app.close()                                                   # twice is harmless

    def test_labels_follow_the_language(self):
        app = self.open(FakeRunner([PROBE]), lang="zh-TW")
        self.assertEqual(self.root.title(), zh("gui.title"))
        self.assertEqual(str(app.buttons["connect"].cget("text")), zh("gui.connect"))
        self.assertIn(zh("check.ok"), self.text())

    def test_buttons_disabled_while_busy(self):
        app = self.open(FakeRunner([PROBE]))
        gate, started = threading.Event(), threading.Event()

        def slow(ui):
            started.set()
            gate.wait(WAIT)
            return 0
        self.assertTrue(app.start_flow(slow))
        self.assertTrue(started.wait(WAIT))
        self.root.update()
        self.assertEqual(set(self.enabled().values()), {False})
        self.assertTrue(app.copy_rbstop_button.instate(["!disabled"]))    # copying starts no flow
        self.assertFalse(app.start_flow(lambda ui: 0))                    # no second flow
        app.buttons["check"].invoke()                                     # a disabled button does nothing
        app.password_entry.insert(0, "typed meanwhile")
        gate.set()
        end = time.monotonic() + WAIT
        while app.worker.busy and time.monotonic() < end:
            time.sleep(0.005)
        self.assertFalse(app.worker.busy)
        # the worker is free, but its on_done has not been pumped yet: the buttons stay disabled
        self.assertEqual(set(self.enabled().values()), {False})
        self.pump(lambda: not app._running)
        self.assertEqual(set(self.enabled().values()), {True})
        self.assertEqual(app.password_entry.get(), "")                    # every flow's end clears it
        self.assertEqual([c[0][2] for c in self.runner.calls], ["import venv, ensurepip"])

    def test_buttons_come_back_when_the_follow_up_fails(self):
        app = self.open(FakeRunner([PROBE]))

        def broken():
            raise RuntimeError("follow-up broke")
        with mock.patch.object(self.root, "report_callback_exception") as report:
            self.assertTrue(app.start_flow(lambda ui: 0, then=broken))
            self.pump(lambda: not app._running)
        self.assertEqual(report.call_count, 1)                            # reported, and the pump goes on
        self.assertEqual(set(self.enabled().values()), {True})
        self.assertTrue(app.start_flow(lambda ui: 0))
        self.pump(lambda: not app._running)

    # --- the password rule ------------------------------------------------------------------------------------
    def assert_password_gone(self, app):
        self.assertEqual(app.password_entry.get(), "")
        skip = (self.runner,)      # the test's fake runner records the askpass environment by design
        for obj in (app, app.worker, app.prompter):
            for name, value in vars(obj).items():
                self.assertNotIn(PW, deep_text(value, skip), "%s.%s" % (type(obj).__name__, name))
        self.assertEqual(app.worker._pending, [])
        self.assertNotIn(PW, self.text())
        self.assertNotIn(PW, self.log_text())
        self.assertNotIn(PW, "\n".join(widget_texts(self.root)))
        for name in self.root.tk.splitlist(self.root.tk.call("info", "globals")):
            try:
                value = str(self.root.getvar(name))
            except tk.TclError:
                continue                     # arrays
            self.assertNotIn(PW, value, name)
        for argv, _env, input_text, _ns in self.runner.calls:
            self.assertFalse(any(PW in a for a in argv), argv)
            self.assertNotIn(PW, input_text or "")

    def test_password_cleared_and_not_kept(self):
        d = self.home / ".ssh"
        d.mkdir()
        (d / "id_rsa").write_text("k", encoding="utf-8")
        (d / "id_rsa.pub").write_text(PUB + "\n", encoding="utf-8")
        app = self.open(self.connect_runner())
        app.host_var.set(HOST)
        app.user_var.set(USER)
        consent = mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True)

        # 1) the fingerprint is declined: nothing is uploaded
        app.password_entry.insert(0, PW)
        with consent, mock.patch.object(gui_dialogs, "ask_fingerprints", return_value=False) as fps:
            self.click("connect")
        self.assertEqual(fps.call_count, 1)
        self.assertEqual(fps.call_args[0][2:], ("eda.example.com", ["ssh-rsa SHA256:G8Q+AleGCZlAuBmwGsV4OBL+rnuhpKv/BaO7+fGR8wo"]))
        self.assertEqual(self.st["uploaded"], 0)
        self.assertIn(en("ssh.fingerprint_declined"), self.text())
        self.assert_password_gone(app)

        # 2) the fingerprint is confirmed and the upload succeeds
        app.password_entry.insert(0, PW)
        with consent, mock.patch.object(gui_dialogs, "ask_fingerprints", return_value=True):
            self.click("connect")
        self.assertEqual(self.st["uploaded"], 1)
        self.assertIn(en("ssh.ready", info="eda"), self.text())
        upload = [c for c in self.runner.calls if "GlobalKnownHostsFile=none" in c[0]][0]
        self.assertEqual(upload[1]["VB_TEMP_ASKPASS"], PW)                 # handed to ssh, through askpass only
        self.assert_password_gone(app)

        # 3) the upload fails and ssh's error output repeats the password: it is shown masked, never as typed
        self.st["upload"] = Result(255, "", "Permission denied, please try again. " + PW)
        app.password_entry.insert(0, PW)
        with consent, mock.patch.object(gui_dialogs, "ask_fingerprints", return_value=True):
            self.click("connect")
        self.assertEqual(self.st["uploaded"], 2)
        self.assertIn(en("ssh.upload_failed", detail="Permission denied, please try again. ***"), self.text())
        self.assert_password_gone(app)

    def test_password_field_empty_means_none(self):
        app = self.open(FakeRunner([PROBE]))
        self.assertIsNone(app.prompter.password())
        app.password_entry.insert(0, PW)
        self.assertEqual(app.prompter.password(), PW)
        self.assertEqual(app.password_entry.get(), "")                    # cleared right after reading

    # --- dialogs ----------------------------------------------------------------------------------------------
    def test_consent_and_download_default_to_no(self):
        app = self.open(FakeRunner([PROBE]))
        plan = [Msg("connect.plan", "info", {"user": USER, "host": HOST, "port": 22}),
                Msg("connect.plan_remote", "info", {"host": HOST})]
        with mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=False) as ask:
            self.assertIs(app.prompter.confirm(plan), False)
            self.assertIs(app.prompter.download(B.BRIDGE_COMMIT), False)
        (title, message), kw = ask.call_args_list[0]
        self.assertEqual(title, en("gui.confirm_title"))
        for line in (en("connect.plan", user=USER, host=HOST, port=22), en("connect.plan_remote", host=HOST),
                     en("cli.proceed")):
            self.assertIn(line, message)
        self.assertEqual(kw["default"], gui_dialogs.messagebox.NO)
        self.assertIs(kw["parent"], self.root)
        (title, message), kw = ask.call_args_list[1]
        self.assertEqual(title, en("gui.download_title"))
        self.assertIn(B.BRIDGE_COMMIT, message)
        self.assertEqual(kw["default"], gui_dialogs.messagebox.NO)
        self.assertIn(en("connect.plan_remote", host=HOST), self.text())   # the plan stays visible

    def press(self, dialog, key, focus):
        """A key press with focus on a widget; without keyboard focus here, run what is bound to the key."""
        dialog.top.focus_force()
        self.root.update()
        focus.focus_set()
        self.root.update()
        target = self.root.focus_get()
        if target is not None:
            self.assertIs(target, focus)
            target.event_generate(key)
            self.root.update()
        if dialog.top.winfo_exists():
            script = dialog.top.bind(key)
            dialog.top.tk.call(re.search(r"\[(\S+)", script).group(1), *(["0"] * script.count(" %")))

    def test_fingerprint_dialog_defaults_to_no(self):
        self.root.deiconify()
        fps = ["ssh-rsa SHA256:abc", "ssh-ed25519 SHA256:def"]
        lookup = "[eda.example.com]:2222"

        def make():
            return gui_dialogs.FingerprintDialog(self.root, "en", lookup, fps)
        d = make()
        self.root.update()
        self.assertEqual(str(d.no.cget("default")), "active")
        self.assertEqual(str(d.yes.cget("default")), "normal")
        self.assertEqual(d.top.focus_lastfor(), d.no)
        shown = "\n".join(widget_texts(d.top))
        for part in [lookup, en("connect.fp_confirm"), en("gui.yes"), en("gui.no")] + fps:
            self.assertIn(part, shown)
        self.assertEqual(d.top.title(), en("gui.fp_title"))
        self.root.tk.call(d.top.protocol("WM_DELETE_WINDOW"))            # closing the dialog is no
        self.assertIs(d.answer, False)
        self.assertFalse(d.top.winfo_exists())
        for key in ("<Return>", "<KP_Enter>", "<Escape>"):
            d = make()
            self.press(d, key, focus=d.yes)                                  # even with Yes focused
            self.assertIs(d.answer, False, key)
            self.assertFalse(d.top.winfo_exists(), key)
        d = make()
        d.yes.invoke()
        self.assertIs(d.answer, True)

        # ask_fingerprints waits for the answer: closed is no, Yes is yes
        made = []
        real = gui_dialogs.FingerprintDialog

        def capture(*a):
            made.append(real(*a))
            return made[-1]
        self.root.after(8000, lambda: [m.top.destroy() for m in made])      # never hang the run
        with mock.patch.object(gui_dialogs, "FingerprintDialog", side_effect=capture):
            self.root.after(100, lambda: self.root.tk.call(made[-1].top.protocol("WM_DELETE_WINDOW")))
            self.assertIs(gui_dialogs.ask_fingerprints(self.root, "en", lookup, fps), False)
            self.root.after(100, lambda: made[-1].yes.invoke())
            self.assertIs(gui_dialogs.ask_fingerprints(self.root, "en", lookup, fps), True)

    # --- buttons, picker and inputs --------------------------------------------------------------------------
    def test_picker_from_env(self):
        self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")
        app = self.open(FakeRunner([PROBE]))
        values = list(app.picker.cget("values"))
        self.assertEqual(values, [en("gui.profile_entry", name="default", user=USER, host=HOST),
                                  en("gui.profile_entry_default", name="v2", user=USER, host=HOST)])
        self.assertEqual(app.picker.current(), 1)                    # the .env default is preselected
        self.assertEqual((app.host_var.get(), app.user_var.get(), app.port_var.get()), (HOST, USER, "22"))
        self.assertEqual(app.selected_profile(), "v2")
        app.host_var.set("other")
        app.port_var.set("2222")
        app.picker.current(0)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertEqual((app.host_var.get(), app.user_var.get(), app.port_var.get()), (HOST, USER, "22"))
        self.assertIsNone(app.selected_profile())                    # the default connection is None

    def test_picker_reports_unreadable_env(self):
        self.write_env("")
        paths.env_file().write_bytes(b"VB_REMOTE_HOST=\xff\xfe\n")
        app = self.open(FakeRunner([PROBE]))
        self.assertIn(en("env.not_utf8", path=str(paths.env_file())), self.text())
        self.assertEqual(len(app.picker.cget("values")), 0)
        self.assertIsNone(app.selected_profile())
        self.assertEqual(str(app.host_entry.cget("state")), "normal")
        paths.env_file().unlink()
        paths.env_file().mkdir()                      # cannot be read at all: reported, nothing breaks
        app._load_profiles()
        self.assertIn(en("cli.failed", detail="x")[:-1], self.text())
        self.assertEqual(len(app.picker.cget("values")), 0)

    def test_bridge_buttons_pass_the_selected_profile(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open(FakeRunner([PROBE]))
        calls = []

        def fake_bridge(runner, ui, cmd, profile=None, *, expr=None, nt=None):
            calls.append((cmd, profile, expr))
            return 0
        with mock.patch.object(flows, "bridge_cmd", fake_bridge):
            for key in ("start", "stop", "status", "doctor", "eval"):
                self.click(key)
            app.picker.current(1)
            app.picker.event_generate("<<ComboboxSelected>>")
            self.click("status")
        self.assertEqual(calls, [("start", None, None), ("stop", None, None), ("status", None, None),
                                 ("doctor", None, None), ("eval", None, "1+2"), ("status", "v2", None)])

    def test_install_bridge_inputs(self):
        app = self.open(FakeRunner([PROBE]))
        got = []

        def fake_install(runner, ui, **kw):
            got.append(kw)
            return 0
        with mock.patch.object(flows, "install_bridge", fake_install):
            self.click("install_bridge")                         # no .env and empty fields: asked to fill them
            self.assertEqual(got, [])
            self.assertIn(en("gui.need_host_user"), self.text())
            app.host_var.set("  " + HOST + " ")
            app.user_var.set(USER)
            self.click("install_bridge")
            self.write_env(BASE_ENV + V2_BLOCK)
            app.host_var.set("")
            app.user_var.set("")
            self.click("install_bridge")                         # with .env: empty fields go as None
        self.assertEqual(got, [dict(host=HOST, user=USER, profile=None, toolkit=None, zip_path=None, sha256=None),
                               dict(host=None, user=None, profile=None, toolkit=None, zip_path=None, sha256=None)])
        self.assertEqual(len(app.picker.cget("values")), 2)        # the picker is read again afterwards

    def test_ssh_buttons_check_their_inputs(self):
        app = self.open(FakeRunner([PROBE]))
        seen = []
        with mock.patch.object(S, "test_only", side_effect=lambda r, h, p, u, emit: seen.append((h, p, u)) or True), \
                mock.patch.object(flows, "connect", side_effect=lambda r, ui, h, p, u: seen.append(("c", h, p, u)) or 0):
            self.click("test_ssh")
            self.click("connect")
            self.assertEqual(seen, [])
            self.assertEqual(self.text().count(en("gui.need_target")), 2)
            app.host_var.set("a b")
            app.user_var.set(USER)
            self.click("test_ssh")                               # checked before ssh sees it
            self.assertEqual(seen, [])
            self.assertIn(en("cli.bad_host", host="a b"), self.text())
            app.host_var.set(HOST)
            app.port_var.set("")
            self.click("test_ssh")
            app.port_var.set("2222")
            self.click("test_ssh")
            self.click("connect")
        self.assertEqual(seen, [(HOST, 22, USER), (HOST, 2222, USER), ("c", HOST, "2222", USER)])

    def test_cli_sentences_get_window_wording(self):
        app = self.open(FakeRunner([PROBE]))
        self.click("start")                                      # no client yet
        self.assertIn(en("gui.not_installed", path=str(paths.bridge_exe(B.bridge_dir(self.home / "virtuoso-toolkit")))),
                      self.text())
        self.assertNotIn("installer install-bridge", self.text())
        self.client()
        self.click("stop")                                       # client but no .env
        self.assertIn(en("gui.env_missing", path=str(paths.env_file())), self.text())
        self.assertNotIn("--host", self.text())

    def test_wording_map_keeps_the_parameters(self):
        fields = string.Formatter()
        for lang in ("en", "zh-TW"):
            cat = load_catalog(lang)
            for old, new in gui.WINDOW_WORDING.items():
                names = [{f for _, f, _, _ in fields.parse(cat[code]) if f} for code in (old, new)]
                self.assertEqual(names[0], names[1], (lang, old, new))

    def test_start_shows_the_load_line_and_copies(self):
        exe = self.client()
        self.write_env(BASE_ENV + V2_BLOCK)
        line = 'load("/tmp/vb/setup.il")'
        out = "bridge says hello\n" + line + "\n"
        app = self.open(FakeRunner([PROBE, (lambda a: a[0] == str(exe), Result(0, out, ""))]))
        self.assertTrue(app.copy_load_button.instate(["disabled"]))
        app.picker.current(1)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.click("start")
        self.assertEqual(app.load_entry.get(), line)
        self.assertEqual(str(app.load_entry.cget("state")), "readonly")
        self.assertIn(en("bridge.load_line", line=line), self.text())
        self.assertIn(en("bridge.switch_hint"), self.text())
        self.assertIn("bridge says hello", self.text())                  # the bridge output as it came
        self.assertNotIn("bridge says hello", self.log_text())           # raw output is never logged
        with mock.patch.object(self.root, "clipboard_clear") as clear, \
                mock.patch.object(self.root, "clipboard_append") as append:
            app.copy_load_button.invoke()
            app.copy_rbstop_button.invoke()
        self.assertEqual(clear.call_count, 2)
        self.assertEqual([c[0][0] for c in append.call_args_list], [line, "RBStop()"])
        self.assertIn(en("bridge.copied"), self.text())
        self.assertIn(en("gui.rbstop_copied"), self.text())

    def test_close_while_a_question_waits(self):
        app = self.open(FakeRunner([PROBE]))
        got = {}

        def flow(ui):
            got["fps"] = ui.confirm_fingerprints(HOST, ["ssh-rsa SHA256:abc"])
            return 0

        def close_then_yes(*a):
            app.close()            # the window is closed while its dialog is open
            return True
        with mock.patch.object(gui_dialogs, "ask_fingerprints", side_effect=close_then_yes):
            self.assertTrue(app.start_flow(flow))
            end = time.monotonic() + WAIT
            while not app.closed and time.monotonic() < end:
                try:
                    self.root.update()
                except tk.TclError:
                    break
                time.sleep(0.01)
        self.assertTrue(app.closed)
        self.assertEqual(got, {"fps": False})
        self.assertFalse(app.worker.busy)
        with self.assertRaises(tk.TclError):
            self.root.winfo_exists()


# --- the window's life cycle ------------------------------------------------------------------------------------

CLOSE_MID_FLOW = r"""
import gc, sys, threading
sys.path.insert(0, {tests!r})
import vbsetup_fakes
from vbsetup_fakes import FakeRunner, temp_home
import tkinter as tk
from vbsetup import gui
from vbsetup.core.messages import Msg
from vbsetup.core.runner import Result

gui.CLOSE_WAIT = 0.2
with temp_home():
    try:
        root = tk.Tk()
    except tk.TclError:
        print("NO_DISPLAY")
        sys.exit(0)
    if sys.platform != "darwin":    # Tk on macOS can hang in update() while the root is withdrawn
        root.withdraw()
    app = gui.App(root, runner=FakeRunner([(lambda a: True, Result(0, "", ""))]), lang="en")
    while app._running:
        root.update()
    gate, started = threading.Event(), threading.Event()

    def flow(ui):                 # a long runner call that is still going when the window closes
        started.set()
        gate.wait(30)
        ui.emit(Msg("check.ok", "ok"))
        return 0
    assert app.start_flow(flow)
    assert started.wait(30)
    app.close()
    del app, root
    gc.collect()                  # what run() does after mainloop, on the main thread
    gate.set()
    for thread in threading.enumerate():
        if thread.name == "vbsetup-flow":
            thread.join(30)
    other = threading.Thread(target=gc.collect)
    other.start()
    other.join()
    print("ok")
"""


class LifeCycleTests(WindowBase):
    def test_close_mid_flow_then_gc_on_another_thread(self):
        """Nothing the flow thread holds keeps a Tk object alive after the window is closed."""
        code = CLOSE_MID_FLOW.format(tests=vbsetup_fakes.HERE)
        res = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True,
                             timeout=120)
        if "NO_DISPLAY" in res.stdout:
            self.skipTest("no display in the child process")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("ok", res.stdout)
        self.assertNotIn("Tcl_AsyncDelete", res.stderr)

    def test_language_switch_waits_for_the_flow(self):
        """No language switch while a flow runs; it comes back when the flow's on_done is pumped."""
        app = self.open(FakeRunner([PROBE]))
        self.assertTrue(app.lang_box.instate(["!disabled"]))
        gate, started = threading.Event(), threading.Event()

        def slow(ui):
            started.set()
            gate.wait(WAIT)
            return 0
        self.assertTrue(app.start_flow(slow))
        self.assertTrue(started.wait(WAIT))
        self.root.update()
        self.assertTrue(app.lang_box.instate(["disabled"]))
        self.assertIsNone(app.switch_lang("zh-TW"))
        self.assertFalse(paths.settings_file().exists())
        self.assertEqual(self.root.title(), en("gui.title"))
        self.assertIsNone(app.replaced_by)
        gate.set()
        self.pump(lambda: not app._running)
        self.assertTrue(app.lang_box.instate(["!disabled"]))

    def test_close_hides_the_window_before_waiting(self):
        """The window disappears at once, then the worker is shut down."""
        app = self.open(FakeRunner([PROBE]))
        self.root.deiconify()
        self.root.update()
        order = []
        withdraw, shutdown = self.root.withdraw, app.worker.shutdown
        with mock.patch.object(self.root, "withdraw", side_effect=lambda: order.append("withdraw") or withdraw()), \
                mock.patch.object(app.worker, "shutdown",
                                  side_effect=lambda *a, **k: order.append("shutdown") or shutdown(*a, **k)):
            app.close()
        self.assertEqual(order, ["withdraw", "shutdown"])

    def test_run_closes_even_when_mainloop_fails(self):
        """run() closes the window in a finally."""
        made = []
        real = gui.App

        def make(*a, **k):
            made.append(real(*a, **k))
            return made[-1]
        with mock.patch.object(gui.tk, "Tk", return_value=self.root), \
                mock.patch.object(gui, "App", side_effect=make), \
                mock.patch.object(self.root, "mainloop", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                gui.run(runner=FakeRunner([PROBE]), lang="en")
        self.assertEqual(len(made), 1)
        self.assertTrue(made[0].closed)
        self.assertFalse(made[0].worker.start(lambda ui: 0, print))
        with self.assertRaises(tk.TclError):
            self.root.winfo_exists()

    def test_picker_disabled_while_busy_and_refilled_on_reload(self):
        """The picker is disabled while a flow runs and is filled again when .env is read again."""
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open(FakeRunner([PROBE]))
        gate, started = threading.Event(), threading.Event()

        def slow(ui):
            started.set()
            gate.wait(WAIT)
            return 0
        self.assertTrue(app.start_flow(slow))
        self.assertTrue(started.wait(WAIT))
        self.root.update()
        self.assertTrue(app.picker.instate(["disabled"]))
        gate.set()
        self.pump(lambda: not app._running)
        self.assertTrue(app.picker.instate(["!disabled", "readonly"]))
        app.picker.current(1)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        app.host_var.set("edited")
        app.user_var.set("edited")
        app.port_var.set("2222")
        self.write_env(BASE_ENV + V2_BLOCK.replace("VB_REMOTE_HOST_v2=eda.example.com",
                                                  "VB_REMOTE_HOST_v2=new.example.com"))
        app._load_profiles("v2")
        self.assertEqual(app.selected_profile(), "v2")
        self.assertEqual((app.host_var.get(), app.user_var.get()), ("new.example.com", USER))
        self.assertEqual(app.port_var.get(), "2222")      # .env keeps no SSH port: the typed one stays

    def test_refill_after_a_flow_keeps_the_typed_port(self):
        """Only a pick by the person resets the SSH port; reading .env again after a flow keeps it."""
        app = self.open(FakeRunner([PROBE]))
        app.host_var.set(HOST)
        app.user_var.set(USER)
        app.port_var.set("2222")

        def fake_install(runner, ui, **kw):
            self.write_env(BASE_ENV + V2_BLOCK)            # nothing was picked before: the .env default is picked
            return 0
        with mock.patch.object(flows, "install_bridge", fake_install):
            self.click("install_bridge")
        self.assertEqual(len(app.picker.cget("values")), 2)
        self.assertEqual(app.picker.current(), 0)
        self.assertEqual((app.host_var.get(), app.user_var.get()), (HOST, USER))
        self.assertEqual(app.port_var.get(), "2222")
        app.picker.current(1)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertEqual(app.port_var.get(), "22")        # a pick by the person resets it

    def test_language_switch_failure_leaves_a_closable_window(self):
        """When the window cannot be built again, it says so, logs it, and its close button still works."""
        app = self.open(FakeRunner([PROBE]))
        with mock.patch.object(gui, "App", side_effect=RuntimeError("rebuild broke")):
            self.assertIsNone(app.switch_lang("zh-TW"))
        self.assertIsNone(app.replaced_by)
        shown = en("gui.rebuild_failed", detail="rebuild broke")
        self.assertIn(shown, "\n".join(widget_texts(self.root)))
        self.assertIn(shown, self.log_text())
        self.root.tk.call(self.root.protocol("WM_DELETE_WINDOW"))
        with self.assertRaises(tk.TclError):
            self.root.winfo_exists()


# --- the window's size --------------------------------------------------------------------------------------------

class FitTests(WindowBase):
    """The window is never smaller than its content asks for (up to the screen), so the host and password
    entries keep their width at a high tk scaling, in both languages and after a language switch."""

    def setUp(self):
        super().setUp()
        # The tk scaling at each moment the window measured the screen. Tk on macOS can put its own scaling back
        # as the window opens or settles, before or after the fit, and the usable screen size depends on it.
        self.fit_scaling = []
        self.usable_size = gui.usable_size

        def measured(root):
            self.fit_scaling.append(float(root.tk.call("tk", "scaling")))
            return self.usable_size(root)
        patcher = mock.patch.object(gui, "usable_size", measured)
        patcher.start()
        self.addCleanup(patcher.stop)

    def scale(self, factor):
        """tk scaling factor, with every named font realized again at it (a size in pixels becomes points).

        Returns the scaling before. It belongs to the display, which the next test's root shares, so the
        caller puts it back while its root is still there.
        """
        old = float(self.root.tk.call("tk", "scaling"))
        self.root.tk.call("tk", "scaling", factor)
        for name in tkfont.names(self.root):
            font = tkfont.Font(root=self.root, name=name, exists=True)
            size = int(font.cget("size"))
            font.configure(size=round(-size / old) if size < 0 else size)
        return old

    def settle(self):
        """Let the window manager apply the size; it may take a moment after the window is shown."""
        end, last = time.monotonic() + 3, None
        while time.monotonic() < end:
            self.root.update()
            now = (self.root.winfo_width(), self.root.winfo_height())
            if self.root.winfo_ismapped() and now == last:
                return now
            last = now
            time.sleep(0.05)
        return last

    def assert_fits(self, app):
        width, height = self.settle()
        # Measure at the scaling the window was fitted at (see setUp).
        self.root.tk.call("tk", "scaling", self.fit_scaling[-1])
        self.root.update_idletasks()
        for entry in (app.host_entry, app.password_entry):
            self.assertGreaterEqual(entry.winfo_width(), entry.winfo_reqwidth(), (app.lang, str(entry)))
        usable_w, usable_h = self.usable_size(self.root)
        content_w, content_h = app.content_size()
        if content_h - app._message_slack() > usable_h:      # the controls scroll: room for the page's scrollbar
            content_w += app.page_bar.winfo_reqwidth()
        need = (min(content_w, usable_w), min(content_h, usable_h))
        self.assertEqual(tuple(self.root.minsize()), need, app.lang)
        self.assertGreaterEqual(width, need[0], app.lang)
        self.assertGreaterEqual(height, need[1], app.lang)
        return width, height

    def run_switches(self, first, *then):
        old = self.scale(2.0)
        try:
            self.root.deiconify()
            app = self.open(FakeRunner([PROBE]), lang=first)
            size = self.assert_fits(app)
            for lang in then:
                new = app.switch_lang(lang)
                self.assertIsNotNone(new)
                self.addCleanup(new.close)
                grown = self.assert_fits(new)
                self.assertTrue(grown[0] >= size[0] and grown[1] >= size[1], (size, grown))   # never smaller
                app, size = new, grown
        finally:
            self.root.tk.call("tk", "scaling", old)

    def test_fits_at_scaling_2_english_first(self):
        self.run_switches("en", "zh-TW")

    def test_fits_at_scaling_2_chinese_first(self):
        self.run_switches("zh-TW", "en", "zh-TW")        # English needs more room: the window grows

    def test_fits_when_tk_puts_its_scaling_back_before_the_fit(self):
        """Tk on macOS can put its own tk scaling back as the window opens, before the window is fitted; on a
        screen the window fills, the check must use the screen size the window was fitted to."""
        for name, value in (("winfo_screenwidth", 1024), ("winfo_screenheight", 768)):
            patcher = mock.patch.object(self.root, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        fit = gui.App._fit

        def fit_after_reset(app, first):
            app.root.tk.call("tk", "scaling", 1.0)
            return fit(app, first)
        patcher = mock.patch.object(gui.App, "_fit", fit_after_reset)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.run_switches("zh-TW", "en", "zh-TW")

    def test_fits_at_scaling_2_on_a_short_screen(self):
        """At scaling 2.0 on 1366x768 the controls scroll, so the width keeps room for the page's scrollbar."""
        for name, value in (("winfo_screenwidth", 1366), ("winfo_screenheight", 768)):
            patcher = mock.patch.object(self.root, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.run_switches("en", "zh-TW")


class ShortScreenTests(WindowBase):
    """A short screen, with about 70 px taken by panels and the title bar: the window fits, every control can be
    scrolled to, and the message area keeps at least three lines with the newest one in view. A large screen
    has no page scrollbar and keeps the sizes the window had before."""

    PANELS = 70

    def open_on(self, width, height, lang="en"):
        for name, value in (("winfo_screenwidth", width), ("winfo_screenheight", height)):
            patcher = mock.patch.object(self.root, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.root.deiconify()
        app = self.open(FakeRunner([PROBE]), lang=lang)
        FitTests.settle(self)
        return app

    def controls(self, app):
        """The buttons, entries and pickers in the part of the window that scrolls."""
        found = []

        def walk(widget):
            for child in widget.winfo_children():
                if isinstance(child, (ttk.Button, ttk.Entry)):        # a Combobox is an Entry
                    found.append(child)
                walk(child)
        walk(app.controls)
        self.assertGreater(len(found), len(FLOW_BUTTONS))
        return found

    def bottom(self, widget):
        return widget.winfo_rooty() + widget.winfo_height()

    def assert_usable(self, app, screen_h):
        self.assertLessEqual(self.root.winfo_height(), screen_h - self.PANELS)
        self.assertLessEqual(self.root.minsize()[1], screen_h - self.PANELS)
        # every control lies inside the scroll region, and scrolling to the end shows the lowest one
        region = [float(v) for v in str(app.canvas.cget("scrollregion")).split()]
        top = app.controls.winfo_rooty()
        controls = self.controls(app)
        self.assertLessEqual(max(self.bottom(w) - top for w in controls), region[3])
        app.canvas.yview_moveto(1.0)
        self.root.update()
        lowest = max(controls, key=self.bottom)
        self.assertLessEqual(self.bottom(lowest), self.bottom(app.canvas))
        app.canvas.yview_moveto(0.0)
        self.root.update()
        # the message area: inside the window, at least three lines tall, the newest line in view
        line = int(self.root.tk.call("font", "metrics", app.messages.cget("font"), "-linespace"))
        self.assertGreaterEqual(app.messages.winfo_height(), 3 * line)
        self.assertLessEqual(self.bottom(app.messages), self.bottom(self.root))
        for n in range(40):
            app.show(Msg("cli.failed", "info", {"detail": "line %d" % n}))
        self.root.update()
        info = app.messages.dlineinfo(app.messages.search("line 39", "1.0"))
        self.assertIsNotNone(info)
        self.assertLessEqual(info[1] + info[3], app.messages.winfo_height())

    def test_fits_1024x768(self):
        self.assert_usable(self.open_on(1024, 768), 768)

    def test_fits_1280x800(self):
        self.assert_usable(self.open_on(1280, 800), 800)

    def test_fits_1600x900_in_both_languages(self):
        app = self.open_on(1600, 900)
        self.assert_usable(app, 900)
        new = app.switch_lang("zh-TW")
        self.assertIsNotNone(new)
        self.addCleanup(new.close)
        FitTests.settle(self)
        self.assert_usable(new, 900)

    def test_very_short_screen_scrolls_the_controls(self):
        app = self.open_on(1024, 560)
        self.assertTrue(app.page_bar.winfo_ismapped())
        self.assert_usable(app, 560)
        # the wheel over a control scrolls the page; over the message area it does not
        for event, kw in (("<MouseWheel>", {"delta": -120}), ("<Button-5>", {})):
            app.canvas.yview_moveto(0.0)
            self.root.update()
            app.buttons["status"].event_generate(event, **kw)
            self.root.update()
            self.assertGreater(app.canvas.yview()[0], 0.0, event)
            before = app.canvas.yview()
            app.messages.event_generate(event, **kw)
            self.root.update()
            self.assertEqual(app.canvas.yview(), before, event)

    def test_one_wheel_step_scrolls_wheel_lines(self):
        """Every control has one wheel handler: one step moves the page by WHEEL_LINES lines."""
        app = self.open_on(1024, 560)
        self.assertTrue(app.page_bar.winfo_ismapped())
        for widget in [*self.controls(app), app.controls, app.canvas]:
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                script = str(widget.bind(sequence))
                self.assertEqual(script.count("_wheel"), 1, (str(widget), sequence, script))
        step = gui.WHEEL_LINES * int(str(app.canvas.cget("yscrollincrement")))
        room = app.controls.winfo_reqheight() - app.canvas.winfo_height()
        self.assertGreater(room, 2 * step)                  # the page can move further than one step
        for event, kw in (("<MouseWheel>", {"delta": -120}), ("<Button-5>", {})):
            app.canvas.yview_moveto(0.0)
            self.root.update()
            app.buttons["status"].event_generate(event, **kw)
            self.root.update()
            self.assertEqual(int(app.canvas.canvasy(0)), step, event)

    def test_wheel_over_a_picker_scrolls_the_page_and_keeps_the_choice(self):
        """A picker under the pointer while scrolling must not switch the connection or the language."""
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open_on(1024, 560)
        self.assertTrue(app.page_bar.winfo_ismapped())
        self.assertEqual(len(app.picker.cget("values")), 2)
        app.host_var.set("typed.example.com")
        app.user_var.set("typed")
        for box in (app.picker, app.lang_box):
            for event, kw in (("<MouseWheel>", {"delta": -120}), ("<Button-5>", {}), ("<MouseWheel>", {"delta": 120}),
                              ("<Button-4>", {})):
                app.canvas.yview_moveto(0.5 if kw.get("delta", 0) > 0 or event == "<Button-4>" else 0.0)
                self.root.update()
                before, choice = app.canvas.canvasy(0), box.current()
                box.event_generate(event, **kw)
                self.root.update()
                self.assertEqual(box.current(), choice, (str(box), event))
                self.assertNotEqual(app.canvas.canvasy(0), before, (str(box), event))     # the page moved
        self.assertEqual((app.host_var.get(), app.user_var.get()), ("typed.example.com", "typed"))
        self.assertEqual(app.lang, "en")
        self.assertIsNone(app.replaced_by)
        app.picker.current(1)                               # a click or the keyboard still picks
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertEqual(app.selected_profile(), "v2")

    def test_large_screen_has_no_page_scrollbar_and_keeps_its_size(self):
        app = self.open_on(2560, 1440)
        self.assertFalse(app.page_bar.winfo_ismapped())
        need = (app.frame.winfo_reqwidth(), app.frame.winfo_reqheight())
        self.assertEqual(tuple(self.root.minsize()), need)
        self.assertEqual((self.root.winfo_width(), self.root.winfo_height()),
                         (max(gui.START_SIZE[0], need[0]), max(gui.START_SIZE[1], need[1])))
        self.assertEqual(app.canvas.winfo_height(), app.controls.winfo_reqheight())    # no blank strip
        app.buttons["status"].event_generate("<MouseWheel>", delta=-120)
        self.root.update()
        self.assertEqual(app.canvas.yview(), (0.0, 1.0))


# --- profiles, skills, rules, noVNC, starters and language ------------------------------------------------------

class ToolTests(WindowBase):
    def invoke(self, button):
        button.invoke()
        self.root.update()
        self.pump(lambda: not self.app._running)

    # --- window wording -------------------------------------------------------------------------------------------
    def test_connect_sentences_get_window_wording(self):
        cases = {"ssh.config_not_utf8": {"path": "p"}, "ssh.config_unreadable": {"path": "p", "detail": "d"},
                 "ssh.proxy_refused": {"host": HOST, "pub": "~/.ssh/id_rsa.pub"}}
        for code, params in cases.items():
            shown = gui.window_wording(Msg(code, "error", params))
            self.assertTrue(shown.code.startswith("gui."), code)
            self.assertEqual(shown.params, params)
            for lang in LANGS:
                self.assertNotIn("installer connect", render(shown, lang), (code, lang))
                self.assertIn("installer connect", render(Msg(code, "error", params), lang))   # CLI unchanged
        d = self.home / ".ssh"
        d.mkdir()
        (d / "id_rsa").write_text("k", encoding="utf-8")
        (d / "id_rsa.pub").write_text(PUB + "\n", encoding="utf-8")
        (d / "config").write_bytes(b"Host x\n  User \xff\xfe\n")
        app = self.open(self.connect_runner())
        app.host_var.set(HOST)
        app.user_var.set(USER)
        self.click("connect")
        self.assertIn(en("gui.config_not_utf8", path=str(d / "config")), self.text())
        self.assertNotIn("installer connect", self.text())
        self.assertIn(en("ssh.config_not_utf8", path=str(d / "config")), self.log_text())   # the log keeps the CLI

    def test_default_set_points_to_the_list_not_p_name(self):
        cli = Msg("profile.default_set", "ok", {"name": "v3"})
        shown = gui.window_wording(cli)
        self.assertEqual((shown.code, shown.params), ("gui.default_set", {"name": "v3"}))
        # the connection without a name is called what the list calls it, not "unnamed"
        for lang, the_list, row, unnamed in (("en", "in the list", f"entry named {gui.DEFAULT_NAME}", "unnamed"),
                                             ("zh-TW", "清單", f"名為 {gui.DEFAULT_NAME} 的項目", "未命名")):
            text = render(shown, lang)
            self.assertNotIn("-p NAME", text, lang)
            self.assertIn(the_list, text, lang)
            self.assertIn(row, text, lang)
            self.assertNotIn(unnamed, text, lang)
            self.assertIn("v3", text, lang)
            self.assertIn("-p NAME", render(cli, lang), lang)                              # CLI unchanged

    # --- skills ---------------------------------------------------------------------------------------------------
    def test_skills_install_asks_with_plan_then_copies(self):
        app = self.open(FakeRunner([PROBE]))
        tool = kit.install_skills_module()
        threads = []
        copy = tool.copy_skills

        def spy(plan, src, dest, stamp=None):
            threads.append(threading.get_ident())
            return copy(plan, src, dest, stamp)
        tool.copy_skills = spy
        dest = self.home / ".claude" / "skills"
        names = [n for n, _ in tool.plan_skills(tool.SKILLS_SRC, str(dest))]
        choice = gui_dialogs.SkillsChoice("claude", "user", None, False)
        with mock.patch.object(kit, "install_skills_module", return_value=tool), \
                mock.patch.object(gui_dialogs, "ask_skills", return_value=choice) as ask, \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=False) as yesno:
            self.click("install_skills")
            self.assertEqual(ask.call_args[0][2], sorted(tool.AGENT_DIRS))
            (title, message), kw = yesno.call_args
            self.assertEqual(title, en("gui.confirm_title"))
            self.assertEqual(kw["default"], gui_dialogs.messagebox.NO)
            self.assertIn(en("gui.skills_plan", count=len(names), agent="claude", path=str(dest)), message)
            for name in names:
                self.assertIn(en("gui.skills_item_new", name=name), message)
            self.assertFalse(dest.exists())                         # no: nothing copied
            self.assertIn(en("cli.declined"), self.text())
            self.assertEqual(threads, [])
            yesno.return_value = True
            self.click("install_skills")
        self.assertTrue((dest / "virtuoso-control" / "SKILL.md").is_file())
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], threading.get_ident())     # copied on the worker thread
        self.assertIn(en("gui.skills_done", count=len(names), path=str(dest)), self.text())
        self.assertIn(en("gui.skills_done", count=len(names), path=str(dest)), self.log_text())

        proj = self.home / "my project"
        proj.mkdir()
        target = proj / ".opencode" / "plugins" / "design-flow"
        choice = gui_dialogs.SkillsChoice("opencode", "project", str(proj), True)
        with mock.patch.object(gui_dialogs, "ask_skills", return_value=choice), \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True) as yesno:
            self.click("install_skills")
        self.assertIn(en("gui.hook_plan_new", path=str(target)), yesno.call_args[0][1])
        self.assertTrue((proj / ".opencode" / "skills" / "virtuoso-control" / "SKILL.md").is_file())
        self.assertTrue((target / "index.ts").is_file())

        with mock.patch.object(gui_dialogs, "ask_skills", return_value=None), \
                mock.patch.object(gui_dialogs.messagebox, "askyesno") as yesno:
            self.click("install_skills")                            # the dialog was cancelled
        yesno.assert_not_called()

    def test_skills_dialog_answers_and_cancels(self):
        self.root.deiconify()
        d = gui_dialogs.SkillsDialog(self.root, "en", ["claude", "codex", "opencode"])
        self.root.update()
        self.assertEqual(d.top.title(), en("gui.skills_title"))
        self.assertEqual((d.agent.get(), d.scope_var.get(), d.hook_var.get()), ("claude", "user", False))
        self.assertTrue(d.project_entry.instate(["disabled"]))
        d.scope_var.set("project")
        d.project_radio.invoke()
        self.assertTrue(d.project_entry.instate(["!disabled"]))
        with mock.patch.object(gui_dialogs, "ask_folder", return_value=str(self.home)):
            d.browse.invoke()
        d.agent.set("opencode")
        d.hook_var.set(True)
        d.ok.invoke()
        self.assertEqual(d.answer, gui_dialogs.SkillsChoice("opencode", "project", str(self.home), True))
        self.assertFalse(d.top.winfo_exists())
        d = gui_dialogs.SkillsDialog(self.root, "en", ["claude"])
        self.root.tk.call(d.top.protocol("WM_DELETE_WINDOW"))
        self.assertIsNone(d.answer)
        d = gui_dialogs.SkillsDialog(self.root, "en", ["claude"])
        d.cancel.invoke()
        self.assertIsNone(d.answer)

    # --- AGENTS.md ------------------------------------------------------------------------------------------------
    def test_rules_existing_agents_saved_as_new(self):
        app = self.open(FakeRunner([PROBE]))
        tool = kit.install_skills_module()
        proj = self.home / "proj"
        proj.mkdir()
        (proj / "AGENTS.md").write_text("my rules", encoding="utf-8")
        with mock.patch.object(gui_dialogs, "ask_folder", return_value=str(proj)), \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True) as yesno:
            self.click("rules")
        message = yesno.call_args[0][1]
        for line in (en("gui.rules_plan", path=str(proj)), en("gui.rules_agents_save_as"),
                     en("gui.rules_claude_new")):
            self.assertIn(line, message)
        self.assertEqual(yesno.call_args[1]["default"], gui_dialogs.messagebox.NO)
        self.assertEqual((proj / "AGENTS.md").read_text(encoding="utf-8"), "my rules")
        self.assertEqual((proj / "AGENTS.new.md").read_bytes(), Path(tool.TEMPLATE).read_bytes())
        self.assertEqual((proj / "CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n")
        self.assertIn(en("gui.rules_wrote", path=str(proj / "AGENTS.new.md")), self.text())
        self.assertIn(en("gui.rules_merge"), self.text())
        self.assertIn(en("gui.rules_merge"), self.log_text())
        with mock.patch.object(gui_dialogs, "ask_folder", return_value=None), \
                mock.patch.object(gui_dialogs.messagebox, "askyesno") as yesno:
            self.click("rules")                                     # no folder chosen: nothing happens
        yesno.assert_not_called()

    # --- noVNC ----------------------------------------------------------------------------------------------------
    def test_vnc_runs_in_background(self):
        script = str(kit.vnc_script())
        seen = []
        main = threading.get_ident()

        class Recording(FakeRunner):
            def run(self, argv, *, timeout, **kw):
                if argv[1:2] == [script]:
                    seen.append((list(argv), timeout, threading.get_ident()))
                return super().run(argv, timeout=timeout, **kw)
        runner = Recording([PROBE, (lambda a: a[1:2] == [script], Result(0, NOVNC_OUT, ""))])
        app = self.open(runner)
        self.click("vnc")                                               # empty
        self.assertIn(en("gui.vnc_need_target"), self.text())
        app.vnc_var.set("eda example:12")
        self.click("vnc")
        self.assertIn(en("gui.vnc_bad_target", target="eda example:12"), self.text())
        app.vnc_var.set("-oProxyCommand=x:12")
        self.click("vnc")
        self.assertEqual(seen, [])
        app.vnc_var.set("eda.example.com:12")
        self.click("vnc")
        self.assertEqual(len(seen), 1)
        argv, timeout, thread = seen[0]
        self.assertEqual(argv, [sys.executable, script, "--target", "eda.example.com:12", "--ensure"])
        self.assertEqual(timeout, 120)
        self.assertNotEqual(thread, main)
        self.assertIn(NOVNC_OUT, self.text())                           # the script's output as it came
        self.assertNotIn(NOVNC_OUT, self.log_text())
        self.assertIn(en("gui.vnc_viewer_hint", address="eda.example.com:5912"), self.text())
        self.assertIn(en("gui.vnc_ready"), self.text())

    # --- starters -------------------------------------------------------------------------------------------------
    def open_starters(self, app):
        app.starters_button.invoke()
        self.root.update()
        d = app.starter_dialog
        self.assertTrue(d.top.winfo_exists())
        return d

    def select(self, d, index):
        d.picker.current(index)
        d.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def test_starter_dialog_renders_every_starter(self):
        app = self.open(FakeRunner([PROBE]))
        d = self.open_starters(app)
        doc = starters.load_doc("en")
        self.assertEqual(len(d.picker.cget("values")), 20)
        self.assertEqual(list(d.picker.cget("values")), [s["title"] for s in doc["starters"]])
        self.assertEqual(d.top.title(), en("starters.title"))
        self.assertEqual(d.text(), starters.fill(doc["starters"][0]["prompt"], en("starters.conn_default")))
        shown = "\n".join(widget_texts(d.top))
        for part in [doc["intro"], en("starters.pick"), en("starters.tips_title"), en("starters.copy"),
                     en("starters.reset")] + doc["tips"]:
            self.assertIn(part, shown)
        app.starters_button.invoke()                    # a second click brings the same dialog forward
        self.assertIs(app.starter_dialog, d)
        d.close()
        self.assertFalse(d.top.winfo_exists())
        app.starters_button.invoke()                    # closed: the next click opens a new one
        self.assertIsNot(app.starter_dialog, d)

    def test_starter_copy_warns_on_unfilled(self):
        app = self.open(FakeRunner([PROBE]))
        d = self.open_starters(app)
        titles = list(d.picker.cget("values"))
        self.select(d, 3)                                               # 4. a new circuit: <...> to fill in
        fields = starters.unfilled_placeholders(d.text())
        self.assertTrue(fields)
        clip = mock.patch.object(self.root, "clipboard_append")
        with mock.patch.object(self.root, "clipboard_clear"), clip as append, \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=False) as ask:
            d.copy_button.invoke()
            self.assertEqual(ask.call_count, 1)
            (title, message), kw = ask.call_args
            self.assertEqual(title, en("starters.unfilled_title"))
            self.assertIn(fields[0], message)
            self.assertEqual(kw["default"], gui_dialogs.messagebox.NO)
            append.assert_not_called()                                  # no: nothing copied
            self.assertEqual(d.feedback.get(), "")
            self.assertNotIn(en("starters.log_copied", title=titles[3]), self.log_text())
            ask.return_value = True
            d.copy_button.invoke()
            self.assertEqual(append.call_args[0][0], d.text())
            self.assertEqual(d.feedback.get(), en("starters.copied_unfilled"))
            self.assertIn(en("starters.log_copied", title=titles[3]), self.log_text())
            self.assertIn(en("starters.log_copied", title=titles[3]), self.text())
            ask.reset_mock()
            self.select(d, 1)                                           # 2. copy as is: nothing to fill in
            self.assertEqual(starters.unfilled_placeholders(d.text()), [])
            d.copy_button.invoke()
            ask.assert_not_called()
            self.assertEqual(d.feedback.get(), en("starters.copied"))
            d.text_box.insert("end", "\n[Optional: <a value>] stays as it is")
            d.copy_button.invoke()                                      # an optional <...> is not unfilled
            ask.assert_not_called()
            self.assertEqual(append.call_args[0][0], d.text())

    def test_starter_phrase_follows_the_picker(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open(FakeRunner([PROBE]))
        d = self.open_starters(app)
        old, new = en("starters.conn_default"), en("starters.conn_named", name="v2")
        self.assertIn(old, d.text())
        d.text_box.insert("1.0", "MY NOTE ")                            # an edit the person made
        app.picker.current(1)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertTrue(d.text().startswith("MY NOTE "))
        self.assertIn(new, d.text())
        self.assertNotIn(old, d.text())
        self.select(d, 4)
        self.assertIn(new, d.text())
        self.assertNotIn(old, d.text())
        self.select(d, 0)
        self.assertTrue(d.text().startswith("MY NOTE "))                # kept while another one was shown
        d.reset_button.invoke()
        self.assertEqual(d.text(), starters.fill(starters.load("en")[0]["prompt"], new))
        self.assertEqual(d.feedback.get(), en("starters.reset_done"))

    def test_starters_warn_when_vb_profile_picks_another_connection(self):
        """I2: the unnamed connection is picked but VB_PROFILE makes v2 the default: commands without -p
        would reach v2. The dialog says so, and Copy asks first (default no)."""
        self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")
        app = self.open(FakeRunner([PROBE]))
        app.picker.current(0)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertIsNone(app.selected_profile())
        d = self.open_starters(app)
        self.select(d, 1)                                               # 2. copy as is: nothing to fill in
        warning = en("starters.default_elsewhere", name="v2", picked=app.picker.get())
        clip = mock.patch.object(self.root, "clipboard_append")
        with mock.patch.object(self.root, "clipboard_clear"), clip as append, \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=False) as ask:
            d.copy_button.invoke()
            self.assertEqual(ask.call_count, 1)
            (title, message), kw = ask.call_args
            self.assertEqual(title, en("starters.default_title"))
            self.assertIn(warning, message)
            self.assertIn(en("starters.copy_anyway"), message)
            self.assertEqual(kw["default"], gui_dialogs.messagebox.NO)
            append.assert_not_called()                                  # no: nothing copied
            self.assertEqual(d.warning.get(), warning)                  # and the dialog says it all along
            self.assertEqual(d.warning_label.winfo_manager(), "grid")
            ask.return_value = True
            d.copy_button.invoke()
            self.assertEqual(append.call_args[0][0], d.text())
            ask.reset_mock()
            app.picker.current(1)                                       # v2, the default: nothing to warn about
            app.picker.event_generate("<<ComboboxSelected>>")
            self.root.update()
            self.assertEqual(d.warning.get(), "")
            self.assertEqual(d.warning_label.winfo_manager(), "")
            d.copy_button.invoke()
            ask.assert_not_called()
            self.assertEqual(d.feedback.get(), en("starters.copied"))

    def test_copy_also_goes_to_a_clipboard_tool_on_linux(self):
        """On Linux, Tk's clipboard empties when the window closes, so the text also goes to a clipboard
        tool (wl-copy, xclip, xsel) off the main thread; without one, a hint says to paste first."""
        main, threads = threading.get_ident(), []

        class Recording(FakeRunner):
            def run(self, argv, *, timeout, **kw):
                if argv[0] == "sh":
                    threads.append(threading.get_ident())
                return super().run(argv, timeout=timeout, **kw)
        runner = Recording([PROBE, (lambda a: a[0] == "sh", OK)])
        app = self.open(runner)
        hint = en("gui.copy_keep_open")

        def tool_calls():
            return [(c[0], c[2]) for c in runner.calls if c[0][0] == "sh"]

        def copy(button, platform, found):
            which = (lambda n: "/usr/bin/" + n if n in found else None)
            with mock.patch.object(sys, "platform", platform), mock.patch("shutil.which", which):
                button.invoke()
            for thread in threading.enumerate():
                if thread.name == "vbsetup-clipboard":
                    thread.join(WAIT)

        with mock.patch.object(self.root, "clipboard_clear"), \
                mock.patch.object(self.root, "clipboard_append") as append:
            copy(app.copy_rbstop_button, "linux", {"xclip", "xsel"})        # the first tool found gets it
            self.assertEqual(tool_calls(), [(["sh", "-c", "exec xclip -selection clipboard >/dev/null 2>&1"],
                                             "RBStop()")])
            self.assertEqual(len(threads), 1)
            self.assertNotEqual(threads[0], main)
            self.assertNotIn(hint, self.text())
            copy(app.copy_rbstop_button, "linux", set())                    # no tool: paste before closing
            self.assertEqual(len(tool_calls()), 1)
            self.assertIn(hint, self.text())
            for platform in ("win32", "darwin"):                            # these keep Tk's clipboard
                copy(app.copy_rbstop_button, platform, {"wl-copy", "xclip", "xsel"})
            self.assertEqual(len(tool_calls()), 1)
            self.assertEqual(self.text().count(hint), 1)
            self.assertEqual(append.call_count, 4)                          # Tk's clipboard every time
            d = self.open_starters(app)
            self.select(d, 1)
            copy(d.copy_button, "linux", set())
            self.assertEqual(d.feedback.get(), en("starters.copied") + "\n" + hint)
            copy(d.copy_button, "linux", {"wl-copy"})
            self.assertEqual(tool_calls()[-1], (["sh", "-c", "exec wl-copy >/dev/null 2>&1"], d.text()))
            self.assertEqual(d.feedback.get(), en("starters.copied"))
        self.assertNotIn(d.text(), self.log_text())                         # the copied text is never logged
        self.assertNotIn(d.text(), self.text())

    def test_last_copy_wins(self):
        """Two copies in a row on Linux: when their hand-offs reach the clipboard tool in the opposite order,
        the tool still ends with the second text, because the older hand-off gives up. Neither hand-off holds
        a window object."""
        runner = FakeRunner([PROBE, (lambda a: a[0] == "sh", OK)])
        app = self.open(runner)
        app._set_loaded('load("/tmp/vb/virtuoso_setup.il")')
        held = []

        class Held:
            """A clipboard thread that waits until the test runs its target."""

            def __init__(self, target=None, args=(), **kw):
                held.append((target, tuple(args), kw))

            def start(self):
                pass
        which = (lambda n: "/usr/bin/" + n if n == "xclip" else None)
        with mock.patch.object(sys, "platform", "linux"), mock.patch("shutil.which", which), \
                mock.patch.object(gui, "threading", types.SimpleNamespace(Thread=Held)), \
                mock.patch.object(self.root, "clipboard_clear"), mock.patch.object(self.root, "clipboard_append"):
            app.copy_load_button.invoke()
            app.copy_rbstop_button.invoke()
        self.assertEqual(len(held), 2)
        for _target, args, kw in held:
            self.assertEqual((kw.get("name"), kw.get("daemon")), ("vbsetup-clipboard", True))
            self.assertFalse(holds_window(args), args)
        for target, args, _kw in reversed(held):        # the second hand-off reaches the tool first
            thread = threading.Thread(target=target, args=args)
            thread.start()
            thread.join(WAIT)
        given = [c[2] for c in runner.calls if c[0][0] == "sh"]
        self.assertEqual(given[-1], gui.RBSTOP)
        self.assertEqual(given, [gui.RBSTOP])           # the older hand-off never reached the tool
        self.root.update()
        self.assertNotIn(en("gui.copy_keep_open"), self.text())

    def test_failing_tool_shows_hint(self):
        """Clipboard tools are found but every one fails: the hint to paste before closing still comes. The
        clipboard thread only posts it; the main thread shows and logs it."""
        main = threading.get_ident()
        runner = FakeRunner([PROBE, (lambda a: a[0] == "sh", Result(1, "", "Error: Can't open display"))])
        app = self.open(runner)
        hint = en("gui.copy_keep_open")
        shown_on = []
        append = app._append

        def recording(text, tag):
            shown_on.append(threading.get_ident())
            append(text, tag)
        app._append = recording
        which = (lambda n: "/usr/bin/" + n if n in ("xclip", "xsel") else None)
        with mock.patch.object(sys, "platform", "linux"), mock.patch("shutil.which", which), \
                mock.patch.object(self.root, "clipboard_clear"), mock.patch.object(self.root, "clipboard_append"):
            app.copy_rbstop_button.invoke()
            for thread in threading.enumerate():
                if thread.name == "vbsetup-clipboard":
                    thread.join(WAIT)
        self.assertEqual([c[0][2] for c in runner.calls if c[0][0] == "sh"],
                         ["exec xclip -selection clipboard >/dev/null 2>&1",
                          "exec xsel --clipboard --input >/dev/null 2>&1"])       # every tool was tried
        self.assertIn(en("gui.rbstop_copied"), self.text())
        self.assertNotIn(hint, self.text())             # nothing was shown from the clipboard thread
        self.pump(lambda: hint in self.text(), timeout=5)   # the main thread shows what was posted
        self.assertEqual(set(shown_on), {main})
        self.assertEqual(self.text().count(hint), 1)
        self.assertIn(hint, self.log_text())

    def test_clipboard_thread_keeps_no_window_alive(self):
        """A clipboard tool still runs when the window closes, with a flow message not yet shown: the window
        can still be collected on the main thread. The thread holds only the queue and a weak reference, and
        closing empties the queue."""
        gate, entered = threading.Event(), threading.Event()

        def slow_tool(argv):
            entered.set()
            gate.wait(WAIT)
            return Result(1, "", "")                    # fails after the window is gone: nobody to tell
        runner = FakeRunner([PROBE, (lambda a: a[0] == "sh", slow_tool)])
        app = gui.App(self.root, runner=runner, lang="en")
        self.pump(lambda: not app._running)
        which = (lambda n: "/usr/bin/" + n if n == "xclip" else None)
        with mock.patch.object(sys, "platform", "linux"), mock.patch("shutil.which", which), \
                mock.patch.object(self.root, "clipboard_clear"), mock.patch.object(self.root, "clipboard_append"):
            app.copy_rbstop_button.invoke()
        self.assertTrue(entered.wait(WAIT))
        threads = [t for t in threading.enumerate() if t.name == "vbsetup-clipboard"]
        self.assertEqual(len(threads), 1)
        app.post(functools.partial(app.show, Msg("check.ok", "ok")))     # queued, never pumped
        gone = weakref.ref(app)
        app.close()
        del app
        gc.collect()
        self.assertIsNone(gone())
        gate.set()
        threads[0].join(WAIT)
        self.assertFalse(threads[0].is_alive())

    def test_declined_copy_clears_feedback(self):
        """No to 'copy anyway?' (unfilled <...>, or another default connection) clears the feedback an earlier
        copy left, so nothing says 'copied' under a copy that did not happen."""
        app = self.open(FakeRunner([PROBE]))
        d = self.open_starters(app)
        self.select(d, 3)                                               # 4. a new circuit: <...> to fill in
        self.assertTrue(starters.unfilled_placeholders(d.text()))
        with mock.patch.object(self.root, "clipboard_clear"), mock.patch.object(self.root, "clipboard_append"), \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True) as ask:
            self.assertTrue(d.copy())
            self.assertEqual(d.feedback.get(), en("starters.copied_unfilled"))
            ask.return_value = False
            self.assertFalse(d.copy())
            self.assertEqual(d.feedback.get(), "")
            self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")     # the unnamed connection is not the default
            app._load_profiles(gui.DEFAULT_NAME)
            self.assertIsNotNone(app._starter_warning())
            self.select(d, 1)                                           # 2. copy as is: nothing to fill in
            ask.return_value = True
            self.assertTrue(d.copy())
            self.assertEqual(d.feedback.get(), en("starters.copied"))
            ask.return_value = False
            self.assertFalse(d.copy())
            self.assertEqual(d.feedback.get(), "")

    def test_starter_warning_uses_picker_label(self):
        """The warning names the picked connection the way the picker shows it (default: alice@eda.example.com),
        in both languages, not as an 'unnamed connection'."""
        self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")
        app = self.open(FakeRunner([PROBE]))
        app.picker.current(0)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        label = app.picker.get()
        self.assertEqual(label, en("gui.profile_entry", name=gui.DEFAULT_NAME, user=USER, host=HOST))
        d = self.open_starters(app)
        self.assertEqual(d.warning.get(), en("starters.default_elsewhere", name="v2", picked=label))
        self.assertIn(label, d.warning.get())
        self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v9\n")         # names a connection .env does not have
        app._load_profiles(gui.DEFAULT_NAME)
        self.assertEqual(app.picker.get(), label)
        self.assertEqual(d.warning.get(), en("starters.default_unknown", picked=label))
        self.assertIn(label, d.warning.get())
        for code in ("starters.default_elsewhere", "starters.default_unknown"):
            self.assertNotIn("unnamed", en(code, name="v2", picked=label))
            self.assertNotIn("未命名", zh(code, name="v2", picked=label))
        new = app.switch_lang("zh-TW")
        self.addCleanup(new.close)
        label = new.picker.get()
        self.assertEqual(label, zh("gui.profile_entry", name=gui.DEFAULT_NAME, user=USER, host=HOST))
        shown = render(new._starter_warning(), "zh-TW")
        self.assertEqual(shown, zh("starters.default_unknown", picked=label))
        self.assertIn(label, shown)
        self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")
        new._load_profiles(gui.DEFAULT_NAME)
        shown = render(new._starter_warning(), "zh-TW")
        self.assertEqual(shown, zh("starters.default_elsewhere", name="v2", picked=label))
        self.assertIn(label, shown)

    # --- profiles -------------------------------------------------------------------------------------------------
    def test_profile_add_delete_and_default(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open(FakeRunner([PROBE]))
        delete, default = app.profile_buttons["delete"], app.profile_buttons["default"]
        self.assertIsNone(app.selected_profile())                       # the default connection is picked
        self.assertTrue(delete.instate(["disabled"]))                   # and cannot be deleted
        app.host_var.set(HOST)
        with mock.patch.object(gui_dialogs, "ask_profile", return_value=("v3", HOST, USER)) as ask, \
                mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True) as yesno:
            self.click("profile_add")
        self.assertEqual(ask.call_args[0][2:], (HOST, USER))            # prefilled from the fields
        self.assertIn(en("profile.add_plan", name="v3", user=USER, host=HOST, remote=65078, local=65079,
                         path=str(paths.env_file()))[:40], yesno.call_args[0][1])
        self.assertIn("VB_REMOTE_HOST_v3=eda.example.com", paths.env_file().read_text(encoding="utf-8"))
        self.assertIn(en("gui.profile_added", name="v3"), self.text())
        self.assertNotIn("installer start -p", self.text())
        self.assertEqual(len(app.picker.cget("values")), 3)
        self.assertEqual(app.selected_profile(), "v3")                  # the new connection is picked
        self.assertTrue(delete.instate(["!disabled"]))
        self.assertTrue(default.instate(["!disabled"]))

        with mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True) as yesno:
            self.invoke(default)
        self.assertIn(en("profile.default_plan", name="v3"), yesno.call_args[0][1])
        self.assertIn("VB_PROFILE=v3", paths.env_file().read_text(encoding="utf-8"))
        self.assertIn(en("gui.default_set", name="v3"), self.text())               # the window's wording
        self.assertNotIn("-p NAME", self.text())
        self.assertIn(en("gui.profile_entry", name=gui.DEFAULT_NAME, user=USER, host=HOST),    # the row it names
                      app.picker.cget("values"))
        self.assertIn(en("profile.default_set", name="v3"), self.log_text())       # the log keeps the CLI sentence
        self.assertEqual(app.selected_profile(), "v3")
        self.assertEqual(app.picker.get(), en("gui.profile_entry_default", name="v3", user=USER, host=HOST))
        self.assertTrue(default.instate(["disabled"]))                  # already the default

        with mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=False):
            self.invoke(delete)                                         # the flow asks; no keeps it
        self.assertIn("VB_REMOTE_HOST_v3", paths.env_file().read_text(encoding="utf-8"))
        with mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True) as yesno:
            self.invoke(delete)
        self.assertIn(en("profile.delete_plan", name="v3"), yesno.call_args[0][1])
        self.assertNotIn("VB_REMOTE_HOST_v3", paths.env_file().read_text(encoding="utf-8"))
        self.assertEqual(len(app.picker.cget("values")), 2)
        self.assertNotIn("v3", [row["name"] for row in app._rows])

        with mock.patch.object(gui_dialogs, "ask_profile", return_value=None), \
                mock.patch.object(gui_dialogs.messagebox, "askyesno") as yesno:
            self.click("profile_add")                                   # cancelled
            with mock.patch.object(gui_dialogs, "ask_profile", return_value=("v4", "", USER)):
                self.click("profile_add")                               # a field left empty
        yesno.assert_not_called()
        self.assertIn(en("gui.need_profile_fields"), self.text())

    def test_delete_resets_port_when_host_changes(self):
        """After Delete the picker moves to the .env default: another host gets port 22, while the same host
        keeps the port that was typed."""
        v3 = ("\n# profile: v3\nVB_REMOTE_HOST_v3=other.example.com\nVB_REMOTE_USER_v3=alice\n"
              "VB_REMOTE_PORT_v3=65078\nVB_LOCAL_PORT_v3=65079\n")
        self.write_env(BASE_ENV + V2_BLOCK + v3)
        app = self.open(FakeRunner([PROBE]))

        def pick_type_and_delete(name):
            app.picker.current([row["name"] for row in app._rows].index(name))
            app.picker.event_generate("<<ComboboxSelected>>")
            self.root.update()
            app.port_var.set("2222")
            with mock.patch.object(gui_dialogs.messagebox, "askyesno", return_value=True):
                self.invoke(app.profile_buttons["delete"])
            self.assertNotIn(name, [row["name"] for row in app._rows])
            self.assertIsNone(app.selected_profile())                   # the default connection is picked now
            self.assertEqual((app.host_var.get(), app.user_var.get()), (HOST, USER))
        pick_type_and_delete("v3")                                      # other.example.com -> eda.example.com
        self.assertEqual(app.port_var.get(), "22")
        pick_type_and_delete("v2")                                      # eda.example.com -> eda.example.com
        self.assertEqual(app.port_var.get(), "2222")

    def test_profile_buttons_disabled_while_busy(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open(FakeRunner([PROBE]))
        app.picker.current(1)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertTrue(app.profile_buttons["delete"].instate(["!disabled"]))
        gate, started = threading.Event(), threading.Event()

        def slow(ui):
            started.set()
            gate.wait(WAIT)
            return 0
        self.assertTrue(app.start_flow(slow))
        self.assertTrue(started.wait(WAIT))
        self.root.update()
        self.assertEqual([b.instate(["disabled"]) for b in app.profile_buttons.values()], [True, True])
        self.assertTrue(app.starters_button.instate(["!disabled"]))     # opening the starters runs no flow
        gate.set()
        self.pump(lambda: not app._running)
        self.assertTrue(app.profile_buttons["delete"].instate(["!disabled"]))

    def test_profile_dialog_answers_and_cancels(self):
        d = gui_dialogs.ProfileDialog(self.root, "en", HOST, USER)
        self.root.update()
        self.assertEqual(d.top.title(), en("gui.profile_add_title"))
        self.assertEqual((d.name_var.get(), d.host_var.get(), d.user_var.get()), ("", HOST, USER))
        d.name_var.set(" v3 ")
        d.ok.invoke()
        self.assertEqual(d.answer, ("v3", HOST, USER))
        d = gui_dialogs.ProfileDialog(self.root, "en", "", "")
        self.root.tk.call(d.top.protocol("WM_DELETE_WINDOW"))
        self.assertIsNone(d.answer)

    # --- language -------------------------------------------------------------------------------------------------
    def test_language_switch_rebuilds_and_keeps_profile(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        app = self.open(FakeRunner([PROBE]))
        self.assertEqual(list(app.lang_box.cget("values")), ["English", "繁體中文"])
        self.assertEqual(app.lang_box.get(), "English")
        app.picker.current(1)
        app.picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        app.host_var.set("typed.example.com")
        app.user_var.set("bob")
        app.port_var.set("2222")
        app.password_entry.insert(0, PW)
        app.lang_box.current(1)
        app.lang_box.event_generate("<<ComboboxSelected>>")
        self.pump(lambda: app.replaced_by is not None)
        new = app.replaced_by
        self.addCleanup(new.close)
        self.assertTrue(app.closed)
        settings = json.loads(paths.settings_file().read_text(encoding="utf-8"))
        self.assertEqual(settings["lang"], "zh-TW")
        self.assertEqual(new.lang, "zh-TW")
        self.assertEqual(self.root.title(), zh("gui.title"))
        self.assertEqual(str(new.buttons["connect"].cget("text")), zh("gui.connect"))
        self.assertEqual(new.lang_box.get(), "繁體中文")
        self.assertEqual(new.selected_profile(), "v2")
        self.assertEqual(new.picker.get(), zh("gui.profile_entry", name="v2", user=USER, host=HOST))
        self.assertEqual((new.host_var.get(), new.user_var.get(), new.port_var.get()),
                         ("typed.example.com", "bob", "2222"))
        self.assertEqual(new.password_entry.get(), "")
        self.assertNotIn(PW, "\n".join(widget_texts(self.root)))
        self.assertFalse(app.frame.winfo_exists())                      # the old widgets are gone
        self.assertEqual(self.root.winfo_children(), [new.frame])
        self.assertIn(zh("lang.saved", lang="zh-TW"), new.messages.get("1.0", "end"))
        self.assertEqual([c[0] for c in self.runner.calls], [[sys.executable, "-c", "import venv, ensurepip"]])
        self.assertIs(new.worker.start(lambda ui: 0, lambda code: None), True)       # the new worker works
        self.pump(lambda: not new.worker.busy)
        self.assertFalse(app.worker.start(lambda ui: 0, print))         # the old one is shut down
        back = new.switch_lang("en")                                    # and back again
        self.addCleanup(back.close)
        self.assertEqual(self.root.title(), en("gui.title"))
        self.assertEqual(back.selected_profile(), "v2")


if __name__ == "__main__":
    unittest.main()
