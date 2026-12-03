"""hooks/design_flow_hook.py: the Claude Code side of the design-flow turn hook (same behaviour as the OpenCode plugin)."""
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import json
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
HOOK = os.path.join(REPO, "hooks", "design_flow_hook.py")
HOOKS_JSON = os.path.join(REPO, "hooks", "hooks.json")
PLUGIN_TS = os.path.join(REPO, "integrations", "opencode", "design-flow", "index.ts")
RUN_SH = os.path.join(REPO, "hooks", "run_python.sh")
FLOW = os.path.join(REPO, "skills", "analog-design-methodology", "scripts", "design_flow.py")
TEMPLATE = os.path.join(REPO, "templates", "AGENTS.template.md")
sys.path.insert(0, os.path.join(REPO, "hooks"))

import design_flow_hook as hook  # noqa: E402
from design_flow_hook import handle, in_design_tree, ran_tracker, tracker_dir_arg  # noqa: E402

ENV = {**os.environ, "PYTHONUTF8": "1"}


def init(folder, cell):
    os.makedirs(folder, exist_ok=True)
    r = subprocess.run([sys.executable, FLOW, "init", "--dir", folder, "--cell", cell],
                       capture_output=True, text=True, encoding="utf-8", env=ENV)
    assert r.returncode == 0, r.stdout + r.stderr


def context(out):
    return out["hookSpecificOutput"]["additionalContext"]


def event(name, proj, sid, **fields):
    """An event as Claude Code sends it: the common fields, then the fields of this event."""
    return {"session_id": sid, "transcript_path": os.path.join(os.path.dirname(proj), sid + ".jsonl"), "cwd": proj,
            "permission_mode": "default", "hook_event_name": name, **fields}


class HookCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = os.path.join(self.tmp, "data")
        self._env = {k: os.environ.get(k) for k in ("CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA", "CLAUDE_PROJECT_DIR")}
        os.environ["CLAUDE_PLUGIN_ROOT"] = REPO
        os.environ["CLAUDE_PLUGIN_DATA"] = self.data
        os.environ.pop("CLAUDE_PROJECT_DIR", None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def project(self, name, designs):
        """A project with AGENTS.md from the template and one design per name; the last one is the newest."""
        proj = os.path.join(self.tmp, name)
        os.makedirs(proj)
        shutil.copy(TEMPLATE, os.path.join(proj, "AGENTS.md"))
        now = time.time()
        for i, rel in enumerate(designs):
            folder = os.path.join(proj, rel)
            init(folder, "c%d" % i)
            stamp = now - 100 * (len(designs) - i)
            os.utime(os.path.join(folder, "design_state.md"), (stamp, stamp))
        return proj


class TestPromptBlock(HookCase):
    def test_p1_newest_of_two_designs_and_other_line(self):
        proj = self.project("p1", [os.path.join("blocks", "B"), os.path.join("blocks", "A")])
        ctx = context(handle("prompt", {"session_id": "s1", "cwd": proj, "prompt": "繼續"}))
        self.assertIn('newest of 2 designs here ("blocks' + os.sep + 'A")', ctx)
        self.assertIn("OTHER  Other design(s) here: blocks" + os.sep + "B", ctx)
        self.assertNotIn("replaces any older plan", ctx)
        self.assertIn("NEXT", ctx)

    def test_single_design_head(self):
        proj = self.project("one", ["work"])
        ctx = context(handle("prompt", {"session_id": "s0", "cwd": proj, "prompt": "continue"}))
        self.assertTrue(ctx.startswith('Design tracker (workspace hook): the present state of the design in "work"'), ctx[:120])
        self.assertIn("It replaces any older plan in this conversation.", ctx)
        self.assertNotIn("OTHER  Other design(s)", ctx)

    def test_p2_same_state_is_not_sent_twice(self):
        proj = self.project("p2", ["work"])
        p = {"session_id": "s2", "cwd": proj, "prompt": "hello"}
        self.assertIsNotNone(handle("prompt", p))
        self.assertIsNone(handle("prompt", p))

    def test_reinject_after_compaction(self):
        proj = self.project("p3", ["work"])
        p = {"session_id": "s1", "cwd": proj, "prompt": "hello"}
        handle("prompt", p)
        self.assertIsNone(handle("session-start", {"session_id": "s1", "cwd": proj, "source": "compact"}))
        self.assertIsNotNone(handle("prompt", p))

    def test_chinese_folder_name(self):
        proj = self.project("zh", ["設計A"])
        ctx = context(handle("prompt", {"session_id": "s3", "cwd": proj, "prompt": "繼續"}))
        self.assertIn("設計A", ctx)

    def test_no_design_no_output(self):
        proj = os.path.join(self.tmp, "empty")
        os.makedirs(proj)
        self.assertIsNone(handle("prompt", {"session_id": "s4", "cwd": proj, "prompt": "hi"}))

    def test_output_event_name(self):
        proj = self.project("ev", ["work"])
        out = handle("prompt", {"session_id": "s5", "cwd": proj, "prompt": "hi"})
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")


class TestFolders(HookCase):
    def test_named_folders_come_first_and_skip_dirs_are_ignored(self):
        proj = self.project("f", ["reg"])
        for rel in ("loose", os.path.join("node_modules", "x"), os.path.join(".claude", "y")):
            os.makedirs(os.path.join(proj, rel))
            with open(os.path.join(proj, rel, "design_state.md"), "w", encoding="utf-8") as fh:
                fh.write("# state\n")
        got = [os.path.relpath(f, proj) for f in hook.state_folders(proj)]
        self.assertEqual(got, ["reg", "loose"])

    def test_plugin_root_and_data_dir_defaults(self):
        os.environ.pop("CLAUDE_PLUGIN_ROOT", None)
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.assertEqual(os.path.normcase(hook.plugin_root()), os.path.normcase(REPO))
        name = "virtuoso-agent-harness-hook" + ("-%d" % os.getuid() if os.name == "posix" else "")
        self.assertEqual(hook.data_dir(), os.path.join(tempfile.gettempdir(), name))


class TestStateFolder(HookCase):
    """Where the session state lives, when it is not used at all, and how old session files go away."""

    def snapshot(self):
        """Every file and folder under the test folder, with its mtime: equal snapshots mean nothing was written."""
        found = []
        for folder, dirs, files in os.walk(self.tmp):
            for name in dirs + files:
                path = os.path.join(folder, name)
                found.append((os.path.relpath(path, self.tmp), os.lstat(path).st_mtime_ns))
        return sorted(found)

    @unittest.skipUnless(os.name == "posix", "POSIX only")
    def test_data_dir_per_user_and_private(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        proj = self.project("own", ["work"])
        sandbox = os.path.join(self.tmp, "tmpdir")
        os.makedirs(sandbox)
        umask = os.umask(0o022)         # a usual umask: 0700 must come from the hook, not from the umask
        try:
            with mock.patch.object(tempfile, "tempdir", sandbox):
                state = hook.data_dir()
                self.assertEqual(state, os.path.join(sandbox, "virtuoso-agent-harness-hook-%d" % os.getuid()))
                self.assertIsNotNone(handle("prompt", event("UserPromptSubmit", proj, "u1", prompt="continue")))
        finally:
            os.umask(umask)
        self.assertEqual(stat.S_IMODE(os.lstat(state).st_mode), 0o700)
        self.assertTrue(os.listdir(os.path.join(state, "sessions")))

    @unittest.skipUnless(os.name == "posix", "POSIX only")
    def test_data_dir_refuses_foreign_or_open_dir(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        proj = self.project("foreign", ["work"])
        work = os.path.join(proj, "work")
        sandbox = os.path.join(self.tmp, "tmpdir")
        target = os.path.join(self.tmp, "planted")
        os.makedirs(sandbox)
        os.makedirs(target, mode=0o700)
        state = os.path.join(sandbox, "virtuoso-agent-harness-hook-%d" % os.getuid())
        events = (("session-start", event("SessionStart", proj, "x1", source="startup")),
                  ("prompt", event("UserPromptSubmit", proj, "x1", prompt="continue")),
                  ("pre-tool", event("PreToolUse", proj, "x1", tool_name="Write", tool_use_id="toolu_01",
                                     tool_input={"file_path": os.path.join(work, "try8.py"), "content": "x = 1\n"})),
                  ("post-tool", event("PostToolUse", proj, "x1", tool_name="Bash", tool_use_id="toolu_02",
                                      tool_input={"command": "python design_flow.py next --dir work"},
                                      tool_response={"stdout": "", "stderr": "", "interrupted": False})))

        def planted_symlink():
            os.symlink(target, state)

        def open_dir():
            os.remove(state)
            os.mkdir(state)
            os.chmod(state, 0o777)

        for plant in (planted_symlink, open_dir):
            plant()
            before = self.snapshot()
            with mock.patch.object(tempfile, "tempdir", sandbox):
                for name, payload in events:
                    self.assertIsNone(handle(name, payload), (plant.__name__, name))
            self.assertEqual(self.snapshot(), before, plant.__name__)
            self.assertEqual(os.listdir(target), [])

    def write_sessions(self, ages):
        """Session files of the given ages in days, as the hook names them; {name: path}."""
        sessions = os.path.join(self.data, "sessions")
        os.makedirs(sessions, exist_ok=True)
        now = time.time()
        paths = {}
        for name, days in ages:
            path = os.path.join(sessions, hashlib.sha1(name.encode("utf-8")).hexdigest() + ".json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(hook._fresh(), fh)
            os.utime(path, (now - days * 86400, now - days * 86400))
            paths[name] = path
        return paths

    def test_prune_keeps_recent_and_locked(self):
        paths = self.write_sessions((("old", 15), ("locked", 15), ("recent", 1)))
        open(paths["locked"] + ".lock", "w").close()        # a hook of that session is running now
        proj = os.path.join(self.tmp, "proj")
        os.makedirs(proj)
        self.assertIsNone(handle("session-start", event("SessionStart", proj, "new", source="startup")))
        self.assertEqual({name: os.path.exists(path) for name, path in paths.items()},
                         {"old": False, "locked": True, "recent": True})

    def test_prune_failure_does_not_change_the_answer(self):
        paths = self.write_sessions((("old", 15),))
        proj = self.project("prunefail", ["work"])
        real_remove = os.remove

        def busy(path, *args, **kwargs):
            if str(path).endswith(".json"):
                raise PermissionError("in use")
            return real_remove(path, *args, **kwargs)

        with mock.patch.object(hook.os, "remove", side_effect=busy):
            self.assertIsNone(handle("session-start", event("SessionStart", proj, "pf", source="resume")))
        self.assertTrue(os.path.exists(paths["old"]))
        self.assertTrue(hook._load("pf")[0]["reinject"])
        self.assertIsNotNone(handle("prompt", event("UserPromptSubmit", proj, "pf", prompt="continue")))

    def test_project_dir_prefers_claude_project_dir(self):
        proj = self.project("pd", ["work"])
        elsewhere = os.path.join(self.tmp, "elsewhere")      # where a `cd` in Bash left the shell
        os.makedirs(elsewhere)
        os.environ["CLAUDE_PROJECT_DIR"] = proj
        out = handle("prompt", event("UserPromptSubmit", elsewhere, "pd1", prompt="continue"))
        self.assertIsNotNone(out)
        self.assertTrue(context(out).startswith('Design tracker (workspace hook): the present state of the design in "work"'))


class TestEvents(HookCase):
    """Events with the fields Claude Code sends, through handle() and through the hook process."""

    def test_registered_events_with_real_payloads(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            registered = {ev: groups[0]["hooks"][0]["command"].split()[-1] for ev, groups in json.load(fh)["hooks"].items()}
        proj = self.project("real", ["work"])
        work = os.path.join(proj, "work")
        sid = "0b3e7c1a-5d2f-4e8b-9a61-2c7f0d4e9b13"
        steps = (("SessionStart", {"source": "startup", "model": "claude-model"}),
                 ("UserPromptSubmit", {"prompt": "continue the design"}),
                 ("PreToolUse", {"tool_name": "Write", "tool_use_id": "toolu_01",
                                 "tool_input": {"file_path": os.path.join(work, "try1.py"), "content": "x = 1\n"}}),
                 ("PostToolUse", {"tool_name": "Read", "tool_use_id": "toolu_02",
                                  "tool_input": {"file_path": os.path.join(work, "design_state.md")},
                                  "tool_response": {"type": "text", "file": {"filePath": os.path.join(work, "design_state.md"),
                                                                             "content": "# state\n", "numLines": 1}}}))
        self.assertEqual(set(registered), {name for name, _ in steps})
        outs = {name: handle(registered[name], event(name, proj, sid, **fields)) for name, fields in steps}
        self.assertIsNone(outs["SessionStart"])
        self.assertEqual(outs["UserPromptSubmit"]["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertIn("NEXT", context(outs["UserPromptSubmit"]))
        self.assertIsNone(outs["PreToolUse"])            # no STOP: the new script may be written
        self.assertIsNone(outs["PostToolUse"])           # one call on the design: counted, no notice yet
        st = hook._load(sid)[0]
        self.assertEqual((st["turn"], st["calls"], st["touched"], st["reinject"]), (1, 1, True, False))
        self.assertEqual(st["project"], proj)

    def test_pre_tool_without_design_scans_and_allows(self):
        proj = os.path.join(self.tmp, "nodesign")
        os.makedirs(proj)
        hook._save("s7", {**hook._fresh(), "level": 2})      # the last brief of this session was at STOP
        scanned = []
        real = hook.state_folders

        def counting(project):
            scanned.append(project)
            return real(project)

        payload = event("PreToolUse", proj, "s7", tool_name="Write", tool_use_id="toolu_03",
                        tool_input={"file_path": os.path.join(proj, "try8.py"), "content": "x = 1\n"})
        with mock.patch.object(hook, "state_folders", side_effect=counting):
            self.assertIsNone(handle("pre-tool", payload))
        self.assertEqual(scanned, [proj])

    def test_tracker_dir_arg_string_args(self):
        proj = os.path.join(self.tmp, "p")
        self.assertEqual(tracker_dir_arg(proj, {"args": "next --dir blocks/A"}), os.path.abspath(os.path.join(proj, "blocks/A")))
        self.assertEqual(tracker_dir_arg(proj, {"tool": "design_flow", "args": 'gate S1.1 --evidence ok.csv --dir "my design"'}),
                         os.path.abspath(os.path.join(proj, "my design")))
        self.assertIsNone(tracker_dir_arg(proj, {"tool": "design_flow", "args": "next"}))
        with open(PLUGIN_TS, encoding="utf-8") as fh:
            self.assertIn("/" + hook._DIR_ARG.pattern + "/", fh.read())     # index.ts reads --dir with the same expression

    def test_process_utf8_cwd_with_space_and_chinese(self):
        proj = self.project("my 專案", ["設計 A"])
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        raw = json.dumps(event("UserPromptSubmit", proj, "u8", prompt="繼續"), ensure_ascii=False).encode("utf-8")
        r = subprocess.run([sys.executable, HOOK, "prompt"], input=raw, capture_output=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        ctx = context(json.loads(r.stdout.decode("utf-8")))
        self.assertTrue(ctx.startswith('Design tracker (workspace hook): the present state of the design in "設計 A"'), ctx[:120])


def flow_rc(*args, cwd=None):
    r = subprocess.run([sys.executable, FLOW, *args], capture_output=True, text=True, encoding="utf-8", env=ENV, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


class TestToolSide(HookCase):
    """The P3 / DRIFT / decide / P4 scenarios that test_design_flow.py runs live against the OpenCode plugin."""

    def two_blocks(self, name="t"):
        """blocks/B is named in AGENTS.md, blocks/A is newer but unregistered: B is the active design."""
        proj = os.path.join(self.tmp, name)
        os.makedirs(proj)
        init(os.path.join(proj, "blocks", "B"), "b")
        init(os.path.join(proj, "blocks", "A"), "a")
        with open(os.path.join(proj, "AGENTS.md"), "w", encoding="utf-8") as fh:
            fh.write("## Project Context\n- Design state file(s): `blocks/B/design_state.md`\n")
        future = time.time() + 60
        os.utime(os.path.join(proj, "blocks", "A", "design_state.md"), (future, future))
        return proj

    def read_payload(self, proj, sid="s1", rel=os.path.join("blocks", "B", "design_state.md")):
        return {"session_id": sid, "cwd": proj, "tool_name": "Read", "tool_input": {"file_path": os.path.join(proj, rel)}}

    def write_payload(self, proj, path, sid="s1"):
        return {"session_id": sid, "cwd": proj, "tool_name": "Write", "tool_input": {"file_path": path, "content": "x = 1\n"}}

    def to_stop(self, proj, sid="s1"):
        p = {"session_id": sid, "cwd": proj, "prompt": "continue"}
        handle("prompt", p)
        last = None
        for _ in range(10):
            handle("post-tool", self.read_payload(proj, sid))
            out = handle("prompt", p)
            last = context(out) if out else last
        self.assertRegex(last or "", r"(?m)^STOP: S1\.1")

    def test_stop_denies_new_script_including_subfolder(self):
        proj = self.two_blocks()
        self.to_stop(proj)
        for rel in (os.path.join("blocks", "B", "try8.py"), os.path.join("blocks", "B", "sub", "try8.py")):
            out = handle("pre-tool", self.write_payload(proj, os.path.join(proj, rel)))
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", rel)
            self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
            self.assertIn("No new script now.", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_stop_allows_existing_script_and_other_places(self):
        proj = self.two_blocks("allow")
        self.to_stop(proj)
        existing = os.path.join(proj, "blocks", "B", "old.py")
        open(existing, "w").close()
        for path in (existing, os.path.join(proj, "blocks", "A", "try8.py"), os.path.join(proj, "blocks", "B", "notes.md"),
                     os.path.join(proj, "blocks", "B", "simulation", "x.py"), os.path.join(proj, "blocks", "B", ".hidden", "x.py")):
            self.assertIsNone(handle("pre-tool", self.write_payload(proj, path)), path)

    def test_stop_denies_windows_path_with_spaces(self):
        proj = self.two_blocks("with space")
        self.to_stop(proj)
        out = handle("pre-tool", self.write_payload(proj, proj + "\\blocks\\B\\try8.py"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_decide_after_next_message_unlocks(self):
        proj = self.two_blocks("decide")
        self.to_stop(proj)
        b = os.path.join(proj, "blocks", "B")
        rc, out = flow_rc("decide", "--gate", "S1.1", "--user", "self-decided in same turn", "--dir", b)
        self.assertEqual(rc, 1, out)
        handle("prompt", {"session_id": "s1", "cwd": proj, "prompt": "option 2"})     # zero-tool STOP turn, user replies
        rc, out = flow_rc("decide", "--gate", "S1.1", "--user", "option 2: +20% current", "--dir", b)
        self.assertEqual(rc, 0, out)
        cmd = 'python design_flow.py decide --gate S1.1 --user "option 2" --dir blocks/B'
        out = handle("post-tool", {"session_id": "s1", "cwd": proj, "tool_name": "Bash", "tool_input": {"command": cmd}})
        self.assertNotRegex(context(out), r"(?m)^STOP: ")
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIsNone(handle("pre-tool", self.write_payload(proj, os.path.join(b, "try8.py"))))

    def test_grep_mentioning_tracker_does_not_reset_drift(self):
        proj = self.two_blocks("drift")
        handle("prompt", {"session_id": "s1", "cwd": proj, "prompt": "continue"})
        outs = [handle("post-tool", self.read_payload(proj)) for _ in range(24)]
        grep = {"session_id": "s1", "cwd": proj, "tool_name": "Grep",
                "tool_input": {"pattern": "design_flow", "path": os.path.join(proj, "blocks", "B")}}
        outs.append(handle("post-tool", grep))
        outs += [handle("post-tool", self.read_payload(proj)) for _ in range(24)]
        notices = [context(o) for o in outs if o]
        self.assertTrue(any("DRIFT  25 tool calls" in n for n in notices), notices[:1])

    def test_three_new_scripts_raise_drift(self):
        proj = self.two_blocks("scripts")
        handle("prompt", {"session_id": "s1", "cwd": proj, "prompt": "continue"})
        out = None
        for k in range(3):
            path = os.path.join(proj, "blocks", "B", f"try{k}.py")
            open(path, "w").close()
            out = handle("post-tool", self.write_payload(proj, path))
        self.assertIn("and 3 new script(s) (try0.py, try1.py, try2.py)", context(out))

    def test_mcp_run_tool_counts_as_tracker(self):
        self.assertTrue(ran_tracker("mcp__plugin_virtuoso-agent-harness_analog__run_tool", {"tool": "design_flow", "args": ["next"]}))
        self.assertTrue(ran_tracker("Bash", {"command": 'python "x/design_flow.py" gate S2 --evidence r.csv'}))
        self.assertFalse(ran_tracker("Grep", {"pattern": "design_flow.py next"}))
        self.assertFalse(ran_tracker("Bash", {"command": "grep design_flow.py notes.md"}))
        self.assertFalse(ran_tracker("mcp__plugin_virtuoso-agent-harness_analog__run_tool", {"tool": "spec_check"}))

    def test_tracker_dir_arg(self):
        proj = os.path.join(self.tmp, "p")
        self.assertEqual(tracker_dir_arg(proj, {"args": ["next", "--dir", "blocks/A"]}), os.path.abspath(os.path.join(proj, "blocks/A")))
        self.assertEqual(tracker_dir_arg(proj, {"command": 'python design_flow.py next --dir "my design"'}),
                         os.path.abspath(os.path.join(proj, "my design")))
        self.assertIsNone(tracker_dir_arg(proj, {"command": "python design_flow.py next"}))

    def test_tracker_dir_selects_design(self):
        proj = self.two_blocks("select")
        handle("prompt", {"session_id": "s1", "cwd": proj, "prompt": "work on A"})
        cmd = "python design_flow.py next --dir blocks/A"
        out = handle("post-tool", {"session_id": "s1", "cwd": proj, "tool_name": "Bash", "tool_input": {"command": cmd}})
        self.assertIn('the present state of the design in "blocks' + os.sep + 'A"', context(out))

    def test_in_design_tree(self):
        f = os.path.join(self.tmp, "w")
        self.assertTrue(in_design_tree(f, os.path.join(f, "a.py")))
        self.assertTrue(in_design_tree(f, os.path.join(f, "sub", "a.py")))
        self.assertTrue(in_design_tree(f.replace(os.sep, "/"), f.replace("/", "\\") + "\\sub\\a.py"))
        self.assertFalse(in_design_tree(f, os.path.join(f, "simulation", "a.py")))
        self.assertFalse(in_design_tree(f, os.path.join(f, ".cache", "a.py")))
        self.assertFalse(in_design_tree(f, f + "2" + os.sep + "a.py"))
        self.assertFalse(in_design_tree(f, f))

    def test_root_design_ignores_unrelated_tools(self):
        proj = os.path.join(self.tmp, "root")
        init(proj, "root_c")
        with open(os.path.join(proj, "AGENTS.md"), "w", encoding="utf-8") as fh:
            fh.write("## Project Context\n- Design state file(s): `./design_state.md`\n")
        p = {"session_id": "s2", "cwd": proj, "prompt": "hi"}
        handle("prompt", p)
        with open(os.path.join(proj, ".design_flow.json"), encoding="utf-8") as fh:
            before = json.load(fh).get("turns", 0)
        handle("post-tool", {"session_id": "s2", "cwd": proj, "tool_name": "WebFetch",
                             "tool_input": {"url": "https://example.org/docs", "prompt": "summarize"}})
        handle("prompt", p)
        with open(os.path.join(proj, ".design_flow.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh).get("turns", 0), before)

    def test_no_design_no_output(self):
        proj = os.path.join(self.tmp, "none")
        os.makedirs(proj)
        calls = []
        real = hook.state_folders

        def counting(project):
            calls.append(project)
            return real(project)

        events = (("session-start", {"source": "startup"}), ("prompt", {"prompt": "hi"}),
                  ("pre-tool", {"tool_name": "Write", "tool_input": {"file_path": os.path.join(proj, "a.py")}}),
                  ("post-tool", {"tool_name": "Bash", "tool_input": {"command": "ls"}}))
        with mock.patch.object(hook, "state_folders", side_effect=counting):
            for ev, extra in events:
                self.assertIsNone(handle(ev, {"session_id": "s9", "cwd": proj, **extra}), ev)
        self.assertEqual(len(calls), 1)


class TestRobustness(TestToolSide):
    def test_concurrent_post_tool_keeps_state(self):
        proj = self.two_blocks("conc")
        handle("prompt", {"session_id": "c1", "cwd": proj, "prompt": "work on A"})
        cmd = "python design_flow.py next --dir blocks/A"
        handle("post-tool", {"session_id": "c1", "cwd": proj, "tool_name": "Bash", "tool_input": {"command": cmd}})
        payload = json.dumps(self.read_payload(proj, "c1", os.path.join("blocks", "A", "design_state.md"))).encode()
        procs = [subprocess.Popen([sys.executable, HOOK, "post-tool"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                 for _ in range(20)]
        for p in procs:
            p.communicate(payload, timeout=60)
        st = hook._load("c1")[0]
        self.assertEqual(os.path.normcase(st["selected"]), os.path.normcase(os.path.join(proj, "blocks", "A")))
        self.assertEqual(st["calls"], 20)
        self.assertEqual([f for f in os.listdir(os.path.join(self.data, "sessions")) if not f.endswith(".json")], [])

    def test_output_survives_a_failed_save(self):
        proj = self.project("savefail", ["work"])
        with mock.patch.object(hook, "_save", side_effect=OSError("locked")):
            self.assertIsNotNone(handle("prompt", {"session_id": "f1", "cwd": proj, "prompt": "hi"}))

    def test_failing_tracker_is_silent(self):
        proj = self.project("fail", ["work"])
        fake = os.path.join(self.tmp, "fakeroot")
        scripts = os.path.join(fake, "skills", "analog-design-methodology", "scripts")
        os.makedirs(scripts)
        with open(os.path.join(scripts, "design_flow.py"), "w", encoding="utf-8") as fh:
            fh.write("import sys\nprint('NEXT  S1.1 partial')\nprint('ERROR: state file broken')\nsys.exit(1)\n")
        os.environ["CLAUDE_PLUGIN_ROOT"] = fake
        self.assertEqual(hook.run_brief(os.path.join(proj, "work"), prompt=True, turn=False), "")
        self.assertIsNone(handle("prompt", {"session_id": "f2", "cwd": proj, "prompt": "hi"}))

    @unittest.skipUnless(shutil.which("bash"), "bash not on PATH")
    def test_run_python_sh_skips_an_old_python3(self):
        fake = os.path.join(self.tmp, "fakebin")
        os.makedirs(fake)
        real = sys.executable.replace("\\", "/")
        for name, body in (("python3", "exit 1\n"), ("python3.9", f'exec "{real}" "$@"\n')):
            path = os.path.join(fake, name)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("#!/bin/sh\n" + body)
            os.chmod(path, 0o755)
        bash = shutil.which("bash")
        # no quotes in the code: MSYS bash on Windows strips quotes when it parses its command line
        r = subprocess.run([bash, RUN_SH, "-c", "print(6*7)"], capture_output=True, text=True,
                           env={**os.environ, "PATH": fake})
        self.assertEqual(r.stdout.strip(), "42", r.stderr)


class TestProcess(unittest.TestCase):
    def test_bad_stdin_is_silent(self):
        for raw in (b"{not json", b"", b"[1, 2]"):
            r = subprocess.run([sys.executable, HOOK, "prompt"], input=raw, capture_output=True)
            self.assertEqual((r.returncode, r.stdout), (0, b""), raw)

    @unittest.skipUnless(shutil.which("bash"), "bash not on PATH")
    def test_run_python_sh_finds_an_interpreter(self):
        # the full path: on Windows a bare "bash" resolves to System32\bash.exe (WSL) before PATH
        r = subprocess.run([shutil.which("bash"), RUN_SH, "-c", "import sys; print(sys.version_info >= (3, 9))"],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "True", r.stderr)

    @unittest.skipUnless(shutil.which("bash"), "bash not on PATH")
    def test_run_python_sh_order_follows_uname(self):
        """Git Bash, MSYS and Cygwin try py -3, python, python3 first; every other system keeps python3 first."""
        with tempfile.TemporaryDirectory() as fake:
            for name, body in (("py", '[ -n "$NO_PY" ] && exit 1\necho py\n'), ("python", "echo python\n"),
                               ("python3", "echo python3\n")):
                path = os.path.join(fake, name)
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write("#!/bin/sh\n" + body)
                os.chmod(path, 0o755)
            for system, no_py, want in (("MINGW64_NT-10.0-26100", "", "py"), ("MSYS_NT-10.0-26100", "1", "python"),
                                        ("CYGWIN_NT-10.0-26100", "", "py"), ("Linux", "", "python3"), ("Darwin", "", "python3")):
                # uname as an exported bash function: Git for Windows' bash.exe puts /usr/bin ahead of PATH
                env = {**os.environ, "PATH": fake, "BASH_FUNC_uname%%": "() {  echo $FAKE_UNAME\n}",
                       "FAKE_UNAME": system, "NO_PY": no_py}
                r = subprocess.run([shutil.which("bash"), RUN_SH, "-c", "pass"], capture_output=True, text=True, env=env)
                self.assertEqual(r.stdout.strip(), want, system + " " + r.stderr)

    @staticmethod
    def fake_pythons(folder, scripts):
        for name, body in scripts:
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("#!/bin/sh\n" + body)
            os.chmod(path, 0o755)

    @unittest.skipUnless(shutil.which("bash"), "bash not on PATH")
    def test_run_python_sh_tries_python3_14_before_python3_13(self):
        with tempfile.TemporaryDirectory() as fake:
            self.fake_pythons(fake, (("python3", "exit 1\n"), ("python3.14", "echo 314\n"), ("python3.13", "echo 313\n")))
            for system in ("Linux", "MINGW64_NT-10.0-26100"):
                env = {**os.environ, "PATH": fake, "BASH_FUNC_uname%%": "() {  echo $FAKE_UNAME\n}", "FAKE_UNAME": system}
                r = subprocess.run([shutil.which("bash"), RUN_SH, "-c", "pass"], capture_output=True, text=True, env=env)
                self.assertEqual(r.stdout.strip(), "314", system + " " + r.stderr)

    @unittest.skipUnless(shutil.which("bash"), "bash not on PATH")
    def test_run_python_sh_says_when_no_python_is_found(self):
        """One English line on stderr, without a path; still exit 0, so a hook never blocks the user."""
        with tempfile.TemporaryDirectory() as fake:
            self.fake_pythons(fake, (("python3", "exit 1\n"),))             # too old
            r = subprocess.run([shutil.which("bash"), RUN_SH, "-c", "print(1)"], capture_output=True, text=True,
                               env={**os.environ, "PATH": fake})
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn("Python 3.9 or newer", lines[0])
        self.assertTrue(lines[0].isascii(), lines[0])
        self.assertNotRegex(lines[0], r"[/\\~]")


if __name__ == "__main__":
    unittest.main()
