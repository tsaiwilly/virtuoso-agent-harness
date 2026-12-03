"""tools/install_skills.py: copy the skills into an agent's folder, and the workspace rules into a project, after asking."""
import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(REPO, "tools", "install_skills.py")
TEMPLATE = os.path.join(REPO, "templates", "AGENTS.template.md")
SKILLS = sorted(d for d in os.listdir(os.path.join(REPO, "skills")) if os.path.isdir(os.path.join(REPO, "skills", d)))


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
        return fh.read()


class InstallCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="inst ")          # a space in every path
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.proj = os.path.join(self.tmp, "my 專案")
        os.makedirs(self.proj)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, *args, stdin=""):
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home, "PYTHONUTF8": "1"}
        return subprocess.run([sys.executable, TOOL, *args], input=stdin, capture_output=True, text=True,
                              encoding="utf-8", env=env, cwd=self.tmp)


class TestSkills(InstallCase):
    def test_fresh_install_claude_user(self):
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        dest = os.path.join(self.home, ".claude", "skills")
        self.assertEqual(len(SKILLS), 6)
        for name in SKILLS:
            self.assertTrue(os.path.isdir(os.path.join(dest, name)), name)
            if os.path.isfile(os.path.join(REPO, "skills", name, "SKILL.md")):
                self.assertTrue(os.path.isfile(os.path.join(dest, name, "SKILL.md")), name)
        self.assertTrue(os.path.isfile(os.path.join(dest, "vnc-connect", "setup_vnc.py")))
        for dirpath, dirs, files in os.walk(dest):
            self.assertNotIn("__pycache__", dirs)
            self.assertFalse([f for f in files if f.endswith(".pyc")])

    def test_plan_is_printed_before_the_question(self):
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", stdin="n\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("new", r.stdout)
        self.assertIn("virtuoso-control", r.stdout)
        self.assertLess(r.stdout.index("virtuoso-control"), r.stdout.index("[y/N]"))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude")))

    def test_decline_leaves_existing_skill(self):
        old = os.path.join(self.home, ".claude", "skills", "virtuoso-control")
        os.makedirs(old)
        with open(os.path.join(old, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("old card")
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", stdin="n\n")
        self.assertIn("replace", r.stdout)
        self.assertEqual(read(os.path.join(old, "SKILL.md")), "old card")
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "skills", "vnc-connect")))

    def test_eof_on_stdin_counts_as_no(self):
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", stdin="")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude")))

    def test_yes_replaces_existing_skill(self):
        old = os.path.join(self.home, ".claude", "skills", "virtuoso-control")
        os.makedirs(old)
        with open(os.path.join(old, "stale.txt"), "w", encoding="utf-8") as fh:
            fh.write("stale")
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", stdin="yes\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(old, "stale.txt")))
        self.assertEqual(read(os.path.join(old, "SKILL.md")), read(os.path.join(REPO, "skills", "virtuoso-control", "SKILL.md")))

    def _backups(self, folder):
        root = folder + ".backup"
        stamps = sorted(os.listdir(root)) if os.path.isdir(root) else []
        return root, stamps

    def test_replace_moves_old_skill_outside_scan_dir(self):
        dest = os.path.join(self.home, ".claude", "skills")
        for name in ("virtuoso-control", "vnc-connect"):
            os.makedirs(os.path.join(dest, name, "mine"))
            with open(os.path.join(dest, name, "mine", "notes.txt"), "w", encoding="utf-8") as fh:
                fh.write("my own notes " + name)
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", stdin="y\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        root, stamps = self._backups(dest)
        self.assertEqual(len(stamps), 1, stamps)                 # one stamp folder for the whole install
        self.assertRegex(stamps[0], r"^\d{8}T\d{6}Z-[0-9a-f]{8}$")
        for name in ("virtuoso-control", "vnc-connect"):
            kept = os.path.join(root, stamps[0], name, "mine", "notes.txt")
            self.assertEqual(read(kept), "my own notes " + name)
            self.assertFalse(os.path.exists(os.path.join(dest, name, "mine")))   # the new copy replaced it
        self.assertFalse(os.path.normcase(os.path.abspath(root)).startswith(os.path.normcase(os.path.abspath(dest)) + os.sep))
        self.assertNotIn(".backup", os.listdir(dest))
        self.assertEqual([n for n in os.listdir(dest) if n.endswith(".backup")], [])
        self.assertIn(root, r.stdout)                            # the plan and the summary say where

    def test_declined_replace_moves_nothing(self):
        dest = os.path.join(self.home, ".claude", "skills")
        old = os.path.join(dest, "virtuoso-control")
        os.makedirs(old)
        with open(os.path.join(old, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("old card")
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", stdin="n\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn(dest + ".backup", r.stdout)                # the plan names the backup location
        self.assertEqual(read(os.path.join(old, "SKILL.md")), "old card")
        self.assertFalse(os.path.exists(dest + ".backup"))

    def test_fresh_install_makes_no_backup_folder(self):
        r = self.run_tool("skills", "--agent", "claude", "--scope", "user", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "skills.backup")))

    def test_hook_folder_backed_up(self):
        hook = os.path.join(self.proj, ".opencode", "plugins", "design-flow")
        os.makedirs(hook)
        with open(os.path.join(hook, "local.txt"), "w", encoding="utf-8") as fh:
            fh.write("my tweak")
        r = self.run_tool("skills", "--agent", "opencode", "--scope", "project", "--project", self.proj,
                          "--with-hook", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        root, stamps = self._backups(os.path.join(self.proj, ".opencode", "plugins"))
        self.assertEqual(len(stamps), 1, stamps)
        self.assertEqual(read(os.path.join(root, stamps[0], "design-flow", "local.txt")), "my tweak")
        self.assertFalse(os.path.exists(os.path.join(hook, "local.txt")))
        self.assertTrue(os.path.isfile(os.path.join(hook, "index.ts")))
        self.assertIn(root, r.stdout)

    def test_other_skills_in_the_folder_are_untouched(self):
        mine = os.path.join(self.home, ".claude", "skills", "my-own-skill")
        os.makedirs(mine)
        with open(os.path.join(mine, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("mine")
        self.run_tool("skills", "--agent", "claude", "--scope", "user", "--yes")
        self.assertEqual(read(os.path.join(mine, "SKILL.md")), "mine")

    def test_dry_run_writes_nothing(self):
        r = self.run_tool("skills", "--agent", "opencode", "--scope", "project", "--project", self.proj, "--with-hook", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("design-flow", r.stdout)
        self.assertEqual(os.listdir(self.proj), [])

    def test_opencode_with_hook(self):
        r = self.run_tool("skills", "--agent", "opencode", "--scope", "project", "--project", self.proj, "--with-hook", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.proj, ".opencode", "skills", "virtuoso-control", "SKILL.md")))
        self.assertTrue(os.path.isfile(os.path.join(self.proj, ".opencode", "plugins", "design-flow", "index.ts")))

    def test_claude_with_hook_prints_plugin_commands(self):
        r = self.run_tool("skills", "--agent", "claude", "--scope", "project", "--project", self.proj, "--with-hook", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("/plugin install virtuoso-agent-harness@virtuoso-agent-harness", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.proj, ".claude", "plugins")))

    def test_dest_overrides_agent_folder(self):
        dest = os.path.join(self.tmp, "custom skills")
        r = self.run_tool("skills", "--agent", "codex", "--scope", "user", "--dest", dest, "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(dest, "analog-design-methodology", "SKILL.md")))

    def test_codex_user_scope(self):
        r = self.run_tool("skills", "--agent", "codex", "--scope", "user", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.home, ".agents", "skills", "vnc-connect", "setup_vnc.py")))

    def test_codex_project_scope(self):
        r = self.run_tool("skills", "--agent", "codex", "--scope", "project", "--project", self.proj, "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.proj, ".agents", "skills", "vnc-connect", "setup_vnc.py")))


class TestRules(InstallCase):
    def test_rules_new_project(self):
        r = self.run_tool("rules", "--project", self.proj, "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(read(os.path.join(self.proj, "AGENTS.md"), "rb"), read(TEMPLATE, "rb"))
        self.assertEqual(read(os.path.join(self.proj, "CLAUDE.md")), "@AGENTS.md\n")

    def test_rules_never_overwrite_agents(self):
        with open(os.path.join(self.proj, "AGENTS.md"), "w", encoding="utf-8") as fh:
            fh.write("my rules")
        r = self.run_tool("rules", "--project", self.proj, "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("AGENTS.new.md", r.stdout)
        self.assertEqual(read(os.path.join(self.proj, "AGENTS.md")), "my rules")
        self.assertEqual(read(os.path.join(self.proj, "AGENTS.new.md"), "rb"), read(TEMPLATE, "rb"))

    def test_rules_claude_md_append_is_idempotent(self):
        with open(os.path.join(self.proj, "CLAUDE.md"), "w", encoding="utf-8") as fh:
            fh.write("# notes")
        self.run_tool("rules", "--project", self.proj, "--yes")
        self.assertEqual(read(os.path.join(self.proj, "CLAUDE.md")), "# notes\n@AGENTS.md\n")
        r = self.run_tool("rules", "--project", self.proj, "--yes")
        self.assertIn("present", r.stdout)
        self.assertEqual(read(os.path.join(self.proj, "CLAUDE.md")), "# notes\n@AGENTS.md\n")

    def test_rules_dry_run_and_decline_write_nothing(self):
        self.assertEqual(self.run_tool("rules", "--project", self.proj, "--dry-run").returncode, 0)
        self.assertEqual(self.run_tool("rules", "--project", self.proj, stdin="n\n").returncode, 1)
        self.assertEqual(os.listdir(self.proj), [])

    def test_rules_missing_project_is_an_error(self):
        r = self.run_tool("rules", "--project", os.path.join(self.tmp, "nope"), "--yes")
        self.assertEqual(r.returncode, 2)


class TestSafety(InstallCase):
    def test_rules_plan_discloses_replacing_agents_new(self):
        for name in ("AGENTS.md", "AGENTS.new.md"):
            with open(os.path.join(self.proj, name), "w", encoding="utf-8") as fh:
                fh.write("mine")
        r = self.run_tool("rules", "--project", self.proj, "--dry-run")
        self.assertIn("replace AGENTS.new.md", r.stdout)

    def test_dest_inside_the_source_is_refused(self):
        for dest in (os.path.join(REPO, "skills"), os.path.join(REPO, "skills", "virtuoso-control")):
            r = self.run_tool("skills", "--agent", "claude", "--dest", dest, "--dry-run")
            self.assertEqual(r.returncode, 2, dest)
        self.assertTrue(os.path.isfile(os.path.join(REPO, "skills", "virtuoso-control", "SKILL.md")))

    def test_claude_hook_advice_from_the_release_zip(self):
        kit = os.path.join(self.tmp, "unzipped kit")
        for part in ("skills", "templates", "integrations", "tools"):
            shutil.copytree(os.path.join(REPO, part), os.path.join(kit, part),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        env = {**os.environ, "HOME": self.home, "USERPROFILE": self.home, "PYTHONUTF8": "1"}
        r = subprocess.run([sys.executable, os.path.join(kit, "tools", "install_skills.py"), "skills", "--agent", "claude",
                            "--scope", "project", "--project", self.proj, "--with-hook", "--yes"],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("marketplace add tsaiwilly/virtuoso-agent-harness", r.stdout)
        self.assertNotIn(kit, r.stdout.split("Installed", 1)[1])


def load_tool():
    spec = importlib.util.spec_from_file_location("_install_skills_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestPublicHelpers(InstallCase):
    """skills_dest and hook_target: what the setup window calls instead of the argparse-shaped helpers."""

    def test_skills_dest_matches_the_command_line_helper(self):
        tool = load_tool()
        home = mock.patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home})
        home.start()
        self.addCleanup(home.stop)
        cases = 0
        for agent in sorted(tool.AGENT_DIRS):
            for scope in ("user", "project"):
                for project in (None, self.proj, "relative dir"):
                    for dest in (None, os.path.join(self.tmp, "custom skills"), "~/elsewhere"):
                        a = argparse.Namespace(agent=agent, scope=scope, project=project, dest=dest)
                        self.assertEqual(tool.skills_dest(agent, scope, project, dest), tool._skills_dest(a),
                                         (agent, scope, project, dest))
                        cases += 1
        self.assertEqual(cases, 54)
        self.assertEqual(tool.skills_dest("codex", "user"), os.path.join(os.path.abspath(self.home), ".agents", "skills"))
        self.assertEqual(tool.skills_dest("claude", "user"), os.path.join(os.path.abspath(self.home), ".claude", "skills"))
        self.assertEqual(tool.skills_dest("opencode", "project", self.proj),
                         os.path.join(self.proj, ".opencode", "skills"))

    def test_hook_target_matches_the_private_helper(self):
        tool = load_tool()
        dest = os.path.join(self.proj, ".opencode", "skills")
        self.assertEqual(tool.hook_target(dest), tool._hook_target(dest))
        self.assertEqual(tool.hook_target(dest), os.path.join(self.proj, ".opencode", "plugins", "design-flow"))


class TestFailedMove(InstallCase):
    """A backup that cannot be made stops the install with a plain message, not a traceback."""

    def setUp(self):
        super().setUp()
        self.tool = load_tool()
        env = mock.patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home})
        env.start()
        self.addCleanup(env.stop)
        self.dest = os.path.join(self.home, ".claude", "skills")
        for name in ("analog-design-methodology", "virtuoso-control"):
            os.makedirs(os.path.join(self.dest, name))
            with open(os.path.join(self.dest, name, "mine.txt"), "w", encoding="utf-8") as fh:
                fh.write(name)

    def run_main(self, *args):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.tool.main(list(args))
        return code, out.getvalue()

    def test_failed_move_reports_the_skill_and_earlier_backups(self):
        real = shutil.move
        calls = []

        def flaky(src, dst, *a, **k):
            calls.append(src)
            if len(calls) == 2:
                raise PermissionError("denied by test")
            return real(src, dst, *a, **k)
        with mock.patch.object(self.tool.shutil, "move", flaky):
            code, out = self.run_main("skills", "--agent", "claude", "--scope", "user", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("virtuoso-control", out)                       # which skill failed
        self.assertIn("denied by test", out)
        self.assertIn("analog-design-methodology", out)              # replaced before the failure
        self.assertIn(self.dest + ".backup", out)                    # where its old version went
        self.assertNotIn("Traceback", out)
        self.assertEqual(read(os.path.join(self.dest, "virtuoso-control", "mine.txt")), "virtuoso-control")  # untouched
        stamp = os.listdir(self.dest + ".backup")[0]
        self.assertEqual(read(os.path.join(self.dest + ".backup", stamp, "analog-design-methodology", "mine.txt")),
                         "analog-design-methodology")

    def test_failed_backup_folder_leaves_no_empty_backup_dir(self):
        with mock.patch.object(self.tool.os, "makedirs", side_effect=[None, PermissionError("read-only")]):
            code, out = self.run_main("skills", "--agent", "claude", "--scope", "user", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("read-only", out)
        self.assertIn("analog-design-methodology", out)
        self.assertFalse(os.path.exists(self.dest + ".backup"))
        self.assertEqual(read(os.path.join(self.dest, "analog-design-methodology", "mine.txt")),
                         "analog-design-methodology")

    def test_failed_move_cleans_the_empty_stamp_folder_it_made(self):
        with mock.patch.object(self.tool.shutil, "move", side_effect=PermissionError("denied by test")):
            code, out = self.run_main("skills", "--agent", "claude", "--scope", "user", "--yes")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.dest + ".backup"))

    def test_failed_hook_move_is_reported(self):
        hook = os.path.join(self.proj, ".opencode", "plugins", "design-flow")
        os.makedirs(hook)
        real = shutil.move

        def flaky(src, dst, *a, **k):
            if os.path.basename(src) == "design-flow":
                raise PermissionError("denied by test")
            return real(src, dst, *a, **k)
        with mock.patch.object(self.tool.shutil, "move", flaky):
            code, out = self.run_main("skills", "--agent", "opencode", "--scope", "project", "--project", self.proj,
                                      "--with-hook", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("design-flow", out)
        self.assertIn("denied by test", out)
        self.assertNotIn("Traceback", out)
        self.assertTrue(os.path.isdir(hook))


if __name__ == "__main__":
    unittest.main()
