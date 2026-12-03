"""dev/release_check.py with an injected runner, and the text of the release and CI workflows."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))

import release_check  # noqa: E402

PLUGIN = ".claude-plugin/plugin.json"
VBSETUP = "installer/vbsetup/__init__.py"
SERVER = "skills/analog-design-methodology/scripts/skill_mcp_server.py"
# the first major of each action that runs on Node 24; later majors (Dependabot's updates) pass too
NODE24_MAJORS = {"actions/checkout": 5, "actions/setup-python": 6, "actions/setup-node": 5,
                 "actions/upload-artifact": 6, "actions/download-artifact": 7}


def read(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as fh:
        return fh.read()


class Runner:
    """A fake subprocess runner: records each command and its environment, fails those whose script name is in
    `failing`, and calls `during(cmd, env)` while a command "runs"."""

    def __init__(self, failing=(), during=None):
        self.calls, self.envs, self.failing, self.during = [], [], failing, during

    def __call__(self, cmd, env=None):
        self.calls.append(list(cmd))
        self.envs.append(env)
        if self.during:
            self.during(cmd, env)
        text = " ".join(cmd)
        return 1 if any(f in text for f in self.failing) else 0


class TestReleaseCheck(unittest.TestCase):
    def run_check(self, argv=(), failing=(), during=None):
        runner = Runner(failing, during)
        lines = []
        code = release_check.main(list(argv), runner=runner, out=lines.append)
        return code, runner, lines

    def test_all_pass_returns_zero(self):
        code, runner, lines = self.run_check()
        self.assertEqual(code, 0)
        self.assertEqual(len(runner.calls), 5)
        self.assertEqual(sum(1 for x in lines if x.startswith("PASS")), 6)       # five commands, then the versions
        self.assertFalse([x for x in lines if x.startswith("FAIL")])
        joined = "\n".join(runner.calls[-1])
        self.assertIn("build_release.py", joined)
        self.assertIn("0.0.0-check", joined)
        self.assertIn("--out", runner.calls[-1])
        self.assertNotIn("dist", runner.calls[-1][runner.calls[-1].index("--out") + 1])

    def test_one_failure_named_and_nonzero(self):
        code, runner, lines = self.run_check(failing=("check_starters.py",))
        self.assertNotEqual(code, 0)
        self.assertEqual(len(runner.calls), 5)
        fails = [x for x in lines if x.startswith("FAIL")]
        self.assertEqual(len(fails), 1)
        self.assertIn("check_starters", fails[0])
        self.assertIn("1 of 6", lines[-2])

    def test_unit_tests_run_in_their_own_temp_folder(self):
        """Anything the unit tests leave in the temp folder fails the step, and the folder is removed afterwards."""
        seen = []

        def during(cmd, env):
            if "unittest" in cmd:
                folder = env["TMPDIR"]
                seen.append(folder)
                self.assertEqual((env["TMP"], env["TEMP"]), (folder, folder))
                self.assertEqual(os.listdir(folder), [])
                for name in ("tmpa1.json", "flow x"):
                    open(os.path.join(folder, name), "w").close()

        code, runner, lines = self.run_check(during=during)
        self.assertNotEqual(code, 0)
        self.assertEqual(len(seen), 1)
        self.assertFalse(os.path.exists(seen[0]))
        fails = [x for x in lines if x.startswith("FAIL")]
        self.assertEqual(fails, ["FAIL unit tests: 2 entries left in the temp folder (flow x, tmpa1.json)"], lines)
        self.assertEqual([e for c, e in zip(runner.calls, runner.envs) if "unittest" not in c], [None] * 4)

    def test_names_file_passed_to_privacy_scan(self):
        _, runner, _ = self.run_check(["--names", "private.txt"])
        public = [c for c in runner.calls if any("check_public.py" in a for a in c)][0]
        self.assertEqual(public[-2:], ["--names", "private.txt"])
        build = [c for c in runner.calls if any("build_release.py" in a for a in c)][0]
        self.assertEqual(build[build.index("--names") + 1], "private.txt")
        _, runner, _ = self.run_check()
        self.assertFalse([c for c in runner.calls if "--names" in c])

    def test_patterns_file_passed_to_privacy_checks(self):
        _, runner, _ = self.run_check(["--names", "private.txt", "--patterns", "patterns.txt"])
        for script in ("check_public.py", "build_release.py", "check_skill.py"):
            call = [c for c in runner.calls if any(script in a for a in c)][0]
            self.assertEqual(call[call.index("--patterns") + 1], "patterns.txt", script)
        public = [c for c in runner.calls if any("check_public.py" in a for a in c)][0]
        self.assertEqual(public[public.index("--names") + 1], "private.txt")
        _, runner, _ = self.run_check()
        self.assertFalse([c for c in runner.calls if "--patterns" in c])

    def test_version_builds_that_version(self):
        _, runner, _ = self.run_check(["--version", "0.1.0"])
        build = runner.calls[-1]
        self.assertEqual(build[build.index("--version") + 1], "0.1.0")

    def test_version_flag_mismatch_fails(self):
        code, _, lines = self.run_check(["--version", "9.9.9"])
        self.assertNotEqual(code, 0)
        fails = [x for x in lines if x.startswith("FAIL")]
        self.assertEqual(len(fails), 1, lines)
        self.assertIn("9.9.9", fails[0])
        for place in (PLUGIN, VBSETUP, SERVER):
            self.assertIn(place, fails[0])
        manifest = json.loads(read(".claude-plugin", "plugin.json"))["version"]
        code, _, lines = self.run_check(["--version", manifest])
        self.assertEqual(code, 0, lines)

    def test_ends_with_one_english_reminder(self):
        _, _, lines = self.run_check()
        self.assertIn("draft release", lines[-1])
        self.assertEqual(lines[-1], "Reminder: review the draft release (files, notes, checksums) before you publish it.")


class TestVersions(unittest.TestCase):
    """The release version lives in three places: plugin.json, vbsetup's __version__ and the MCP server's SERVER_INFO."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def tree(self, plugin="0.1.0", vbsetup="0.1.0", server="0.1.0", vbsetup_head=""):
        """A fake repo root holding the three places; None leaves that file out."""
        texts = {PLUGIN: plugin and json.dumps({"name": "x", "version": plugin}),
                 VBSETUP: vbsetup and f'{vbsetup_head}"""vbsetup."""\n\n__version__ = "{vbsetup}"\n',
                 SERVER: server and f'import sys\n\nSERVER_INFO = {{"name": "analog-skills", "version": "{server}"}}\n'}
        for rel, text in texts.items():
            if text is not None:
                path = os.path.join(self.tmp, *rel.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
        return self.tmp

    def run_in(self, root, argv=()):
        lines = []
        with mock.patch.object(release_check, "REPO", root):
            code = release_check.main(list(argv), runner=Runner(), out=lines.append)
        return code, lines

    def test_the_repo_names_one_version_in_all_three_places(self):
        found = release_check.manifest_versions()
        self.assertEqual({place for place, _ in found}, {PLUGIN, VBSETUP, SERVER})
        manifest = json.loads(read(".claude-plugin", "plugin.json"))["version"]
        self.assertEqual({version for _, version in found}, {manifest})

    def test_python_files_are_read_not_imported(self):
        root = self.tree(vbsetup_head='raise SystemExit("imported")\n')
        with mock.patch.object(release_check, "REPO", root):
            self.assertIn((VBSETUP, "0.1.0"), release_check.manifest_versions())

    def test_matching_versions_pass(self):
        code, lines = self.run_in(self.tree())
        self.assertEqual(code, 0, lines)
        self.assertIn("PASS versions agree (0.1.0)", lines)
        code, lines = self.run_in(self.tree(), ["--version", "0.1.0"])
        self.assertEqual(code, 0, lines)

    def test_versions_that_differ_fail(self):
        code, lines = self.run_in(self.tree(vbsetup="0.2.0"))
        self.assertNotEqual(code, 0)
        fails = [x for x in lines if x.startswith("FAIL")]
        self.assertEqual(len(fails), 1, lines)
        self.assertIn(VBSETUP + " 0.2.0", fails[0])
        self.assertIn(SERVER + " 0.1.0", fails[0])

    def test_a_place_without_a_version_fails(self):
        code, lines = self.run_in(self.tree(server=None))
        self.assertNotEqual(code, 0)
        fails = [x for x in lines if x.startswith("FAIL")]
        self.assertEqual(len(fails), 1, lines)
        self.assertIn(SERVER, fails[0])
        self.assertNotIn(PLUGIN, fails[0])
        code, lines = self.run_in(self.tree(server=None), ["--version", "0.1.0"])
        self.assertNotEqual(code, 0)
        self.assertEqual([x for x in lines if x.startswith("FAIL")], fails, lines)
        self.assertFalse([x for x in lines if x.startswith("PASS versions")], lines)    # no pass next to the fail

    def test_no_readable_version_fails(self):
        for argv in ((), ("--version", "0.1.0")):
            code, lines = self.run_in(self.tmp, argv)
            self.assertNotEqual(code, 0, argv)
            fails = [x for x in lines if x.startswith("FAIL")]
            self.assertTrue(fails, lines)
            for place in (PLUGIN, VBSETUP, SERVER):
                self.assertIn(place, fails[0])


def workflow(name):
    return read(".github", "workflows", name)


def job(text, name):
    """The text of one job, from its key under jobs: to the next job."""
    return re.search(rf"(?ms)^  {re.escape(name)}:\n.*?(?=^  \S|^\S|\Z)", text).group(0)


def run_scripts(text):
    """The shell text of every run: step, one-line or block."""
    lines, scripts = text.splitlines(), []
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)(?:- )?run: ?(.*)$", line)
        if not m:
            continue
        if m.group(2).strip() != "|":
            scripts.append(m.group(2))
            continue
        body = []
        for nxt in lines[i + 1:]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= len(m.group(1)):
                break
            body.append(nxt)
        scripts.append("\n".join(body))
    return scripts


def notes_program():
    """The Python program the release workflow runs to cut the version's section out of CHANGELOG.md."""
    script = next(s for s in run_scripts(workflow("release.yml")) if "CHANGELOG.md" in s).splitlines()
    start = next(i for i, ln in enumerate(script) if "<<'EOF'" in ln) + 1
    end = next(i for i in range(start, len(script)) if script[i].strip() == "EOF")
    return textwrap.dedent("\n".join(script[start:end]))


class TestWorkflows(unittest.TestCase):
    def test_release_workflow_is_draft_only(self):
        text = workflow("release.yml")
        self.assertIn("--draft", text)
        self.assertRegex(text, r"(?m)^on:\n  push:\n    tags:\n      - ['\"]?v\*['\"]?\n  workflow_dispatch:\n")
        self.assertNotRegex(text, r"(?m)^  pull_request")
        self.assertRegex(text, r"(?m)^permissions:\n  contents: read\n")
        self.assertEqual(len(re.findall(r"contents: write", text)), 1)
        self.assertIn("contents: write", job(text, "draft-release"))
        self.assertNotIn("--no-verify-tag", text)
        self.assertIn("--verify-tag", text)

    def test_only_the_tag_run_creates_the_draft(self):
        text = workflow("release.yml")
        draft = job(text, "draft-release")
        self.assertRegex(draft, r"(?m)^    if: github\.event_name == 'push'$")
        self.assertEqual(text.count("gh release create"), 1)
        self.assertIn("gh release create", draft)
        build = job(text, "skills-zip")                # a manual run takes the version from plugin.json
        self.assertIn('if [ "$GITHUB_EVENT_NAME" = "push" ]; then', build)
        self.assertIn('version="${GITHUB_REF_NAME#v}"', build)
        self.assertIn('json.load(open(".claude-plugin/plugin.json", encoding="utf-8"))["version"]', build)
        self.assertIn('python -X utf8 dev/release_check.py --version "$VERSION"', build)
        self.assertIn('python -X utf8 dev/build_release.py --version "$VERSION"', build)

    def test_draft_has_checksums_notes_and_prerelease_flag(self):
        draft = job(workflow("release.yml"), "draft-release")
        self.assertIn("sha256sum *.zip console.exe > SHA256SUMS.txt", draft)
        self.assertRegex(draft, r"(?m)^        working-directory: assets$")
        create = [s for s in run_scripts(draft) if "gh release create" in s][0]
        for needed in ("--draft", "--verify-tag", "--notes-file notes/notes.md", "assets/*.zip", "assets/console.exe",
                       "assets/SHA256SUMS.txt"):
            self.assertIn(needed, create)
        self.assertIn('case "$GITHUB_REF_NAME" in *-*) flags+=(--prerelease) ;; esac', create)
        self.assertIn('"${flags[@]}"', create)

    def test_write_job_pins_its_actions_to_a_commit(self):
        """A full commit SHA with its release as a comment; Dependabot moves both together."""
        uses = re.findall(r"uses: (\S+)(.*)", job(workflow("release.yml"), "draft-release"))
        self.assertTrue(uses)
        for action, comment in uses:
            self.assertRegex(action + comment, r"^[\w-]+/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")

    def test_actions_are_at_their_node24_majors_or_later(self):
        for name in ("ci.yml", "release.yml"):
            for action, ref, comment in re.findall(r"uses: ([\w-]+/[\w-]+)@(\S+)(.*)", workflow(name)):
                self.assertIn(action, NODE24_MAJORS,
                              f"{name} uses {action}: add its first Node 24 major to NODE24_MAJORS in this test")
                version = comment.strip().lstrip("#").strip() if re.fullmatch(r"[0-9a-f]{40}", ref) else ref
                major = re.match(r"v(\d+)\b", version)
                self.assertTrue(major, f"{name}: {action}@{ref}{comment} names no vN version")
                self.assertGreaterEqual(int(major.group(1)), NODE24_MAJORS[action], f"{name}: {action}@{version}")

    def test_concurrency_blocks(self):
        self.assertRegex(workflow("release.yml"),
                         r"(?m)^concurrency:\n  group: release-\$\{\{ github\.ref \}\}\n  cancel-in-progress: false$")
        # a newer push to a pull request replaces its run; every push to main keeps its own run (its own group, since
        # GitHub also cancels a run that is still waiting in a group when a newer one arrives)
        self.assertRegex(workflow("ci.yml"),
                         r"(?m)^concurrency:\n"
                         r"  group: ci-\$\{\{ github\.event_name == 'pull_request' && github\.ref \|\| github\.sha \}\}\n"
                         r"  cancel-in-progress: \$\{\{ github\.event_name == 'pull_request' \}\}$")

    def test_no_expressions_in_run_scripts(self):
        for name in ("ci.yml", "release.yml"):
            scripts = run_scripts(workflow(name))
            self.assertGreater(len(scripts), 3, name)
            for script in scripts:
                self.assertNotIn("${{", script, name)

    def test_ci_triggers_and_matrix(self):
        text = workflow("ci.yml")
        self.assertRegex(text, r"(?m)^on:\n  push:\n    branches: \[main\]\n  pull_request:\n")
        self.assertRegex(job(text, "test"), r'(?m)^          - os: macos-latest\n            python: "3\.12"$')

    def test_rocky8_installs_git_and_tar_before_checkout(self):
        rocky = job(workflow("ci.yml"), "installer-rocky8")
        install = rocky.index("dnf install -y git tar python36 python39 openssh-clients")
        self.assertLess(install, rocky.index("actions/checkout"))

    def test_ci_checks_starters(self):
        self.assertIn("python -X utf8 dev/check_starters.py", workflow("ci.yml"))

    def test_every_job_has_a_time_limit(self):
        """A hung job stops early instead of running for the 6-hour default (macOS minutes count tenfold)."""
        for name in ("ci.yml", "release.yml"):
            text = workflow(name)
            jobs = re.findall(r"(?m)^  ([\w-]+):\n", text.split("\njobs:\n", 1)[1])
            self.assertGreaterEqual(len(jobs), 3, name)
            for key in jobs:
                limit = re.search(r"(?m)^    timeout-minutes: (\d+)$", job(text, key))
                self.assertTrue(limit, f"{name}: job {key} has no timeout-minutes")
                self.assertLessEqual(int(limit.group(1)), 30, f"{name}: job {key}")


class TestReleaseNotes(unittest.TestCase):
    """The draft's notes are the version's section of CHANGELOG.md, cut out by a program inside release.yml."""

    def notes(self, version, changelog=None):
        cwd = REPO
        if changelog is not None:
            cwd = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, cwd, True)
            with open(os.path.join(cwd, "CHANGELOG.md"), "w", encoding="utf-8") as fh:
                fh.write(changelog)
        return subprocess.run([sys.executable, "-X", "utf8", "-", version], input=notes_program(), cwd=cwd,
                              capture_output=True, text=True, encoding="utf-8")

    def test_the_manifest_version_has_notes(self):
        version = json.loads(read(".claude-plugin", "plugin.json"))["version"]
        r = self.notes(version)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip(), "the section is empty")
        self.assertNotIn("## ", r.stdout)

    def test_changelog_starts_at_0_1_0(self):
        text = read("CHANGELOG.md")
        headings = re.findall(r"(?m)^## .*$", text)
        for heading in headings:                       # the notes program finds a section by "## <version> "
            self.assertRegex(heading, r"^## \d+\.\d+\.\d+(-[0-9A-Za-z.]+)? – \d{4}-\d{2}-\d{2}$")
        self.assertEqual(headings[-1], "## 0.1.0 – 2026-12-02")      # the oldest entry: no history before it
        section = text.split(headings[-1], 1)[1]
        self.assertIn("First public release", section)
        self.assertEqual(len(re.findall(r"(?m)^- ", section)), 5)

    def test_section_is_found_by_its_exact_version(self):
        log = ("# Changelog\n\n## 0.2.0-rc1 – 2027-01-02\n\nrc notes\n\n## 0.1.0 – 2026-12-02\n\n- final\n- notes\n\n"
               "## 0.0.9 – 2026-01-01\n\nold\n")
        self.assertEqual(self.notes("0.1.0", log).stdout, "- final\n- notes\n")
        self.assertEqual(self.notes("0.2.0-rc1", log).stdout, "rc notes\n")
        self.assertEqual(self.notes("0.0.9", log).stdout, "old\n")

    def test_a_missing_or_empty_section_fails(self):
        log = "# Changelog\n\n## 0.1.0-rc1 – 2026-11-30\n\n## 0.1.0 – 2026-12-02\n\nnotes\n"
        for version in ("0.2.0", "0.1", "0.1.0-rc1", "1.0"):
            r = self.notes(version, log)
            self.assertNotEqual(r.returncode, 0, version)
            self.assertEqual(r.stdout, "", version)
            self.assertIn(version, r.stderr)


if __name__ == "__main__":
    unittest.main()
