"""Skill text and scripts work on Windows and Linux, and in any agent (not only OpenCode)."""
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))
sys.path.insert(0, os.path.join(REPO, "skills", "virtuoso-design-sim", "scripts"))

import _paths  # noqa: E402
from portability import nonportable  # noqa: E402


def run_check_skill_errors():
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(REPO, "dev", "check_skill.py")],
                       capture_output=True, text=True, encoding="utf-8", cwd=REPO)
    return [ln for ln in r.stdout.splitlines() if ln.startswith("ERROR")]


class TestPortability(unittest.TestCase):
    def test_no_nonportable_text_in_skills(self):
        self.assertEqual([e for e in run_check_skill_errors() if "non-portable" in e], [])

    def test_bridge_python_hint_per_os(self):
        with mock.patch.object(_paths.os, "name", "nt"):
            self.assertTrue(_paths.bridge_python_hint().endswith("\\.venv\\Scripts\\python.exe"))
        with mock.patch.object(_paths.os, "name", "posix"):
            self.assertTrue(_paths.bridge_python_hint().endswith("/.venv/bin/python"))

    def test_rule_allows_explicit_pairs(self):
        self.assertEqual(nonportable("Windows: `.venv\\Scripts\\python.exe` / Linux: `.venv/bin/python`"), [])

    def test_rule_catches_each_pattern(self):
        for line in (".opencode\\skills\\x", ".opencode/skills/x", "run .venv\\Scripts\\python.exe",
                     "%USERPROFILE%\\x", "load @virtuoso-control first"):
            self.assertNotEqual(nonportable(line), [], line)
        for ok in ("the `virtuoso-control` skill", "user@virtuoso-control-host", "a .venv folder"):
            self.assertEqual(nonportable(ok), [], ok)


class TestSkillsLayout(unittest.TestCase):
    def test_file_directly_under_skills_reported(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "dev"))
            ignore = shutil.ignore_patterns("__pycache__")
            for tree in ("skills", "templates"):
                shutil.copytree(os.path.join(REPO, tree), os.path.join(tmp, tree), ignore=ignore)
            for name in ("check_skill.py", "agents_template.py", "check_public.py", "portability.py"):
                shutil.copy(os.path.join(REPO, "dev", name), os.path.join(tmp, "dev", name))
            with open(os.path.join(tmp, "skills", "NOTES.md"), "w", encoding="utf-8") as fh:
                fh.write("stray note\n")
            r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(tmp, "dev", "check_skill.py")],
                               capture_output=True, text=True, encoding="utf-8", cwd=tmp)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("ERROR skills/NOTES.md: file outside a skill folder", r.stdout.splitlines())
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
