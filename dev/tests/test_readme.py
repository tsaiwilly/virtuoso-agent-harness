"""README.md and README.zh-TW.md: same outline, linked to each other, same install commands."""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
FILES = ("README.md", "README.zh-TW.md")


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def count_h2(text):
    return len(re.findall(r"^## ", text, re.M))


class TestReadme(unittest.TestCase):
    def test_same_outline(self):
        self.assertGreaterEqual(count_h2(read("README.md")), 5)
        self.assertEqual(count_h2(read("README.md")), count_h2(read("README.zh-TW.md")))

    def test_cross_links(self):
        top = lambda f: "\n".join(read(f).splitlines()[:4])   # noqa: E731 - the link sits right under the title
        self.assertIn("(README.zh-TW.md)", top("README.md"))
        self.assertIn("(README.md)", top("README.zh-TW.md"))

    def test_install_commands(self):
        for f in FILES:
            text = read(f)
            self.assertIn("claude plugin install virtuoso-agent-harness@virtuoso-agent-harness", text, f)
            self.assertIn("claude plugin marketplace add tsaiwilly/virtuoso-agent-harness", text, f)
            self.assertIn("install_skills.py", text, f)
            self.assertIn("https://github.com/Arcadia-1/virtuoso-bridge-lite", text, f)

    def test_linux_installer_documented(self):
        for f in FILES:
            self.assertIn("python3 installer", read(f), f)
        self.assertNotIn("next release", read("README.md"))
        self.assertNotIn("下一版", read("README.zh-TW.md"))

    def test_installer_window_documented(self):
        for f in FILES + ("installer/README.md", "installer/README.zh-TW.md"):
            self.assertIn("installer gui", read(f), f)

    def test_installer_safety_claims_are_accurate(self):
        for f in FILES:
            text = read(f)
            for needle in ("`authorized_keys`", "`.env`", "`AGENTS.md`", "`--yes`"):
                self.assertIn(needle, text, (f, needle))
        self.assertNotIn("asks before it writes anything", read("README.md"))
        self.assertNotIn("寫入任何東西之前", read("README.zh-TW.md"))
        common = ("vbsetup.json", "vbsetup.log.1", "ProxyJump", "python3.9 installer", "PyPI", "--zip", "sticky")
        per_lang = {"installer/README.md": ("required when there is no terminal", "only gets one appended line"),
                    "installer/README.zh-TW.md": ("沒有終端機時必須提供", "只會多附加一行")}
        for f, own in per_lang.items():
            text = read(f)
            self.assertNotIn("Every changed file is backed up", text)
            self.assertNotIn("每個被改動的檔案", text)
            for needle in common + own:
                self.assertIn(needle, text, (f, needle))

    def test_commands_named_in_readme_exist(self):
        for f in FILES:
            for flag in re.findall(r"install_skills\.py (skills|rules)", read(f)):
                self.assertIn(flag, ("skills", "rules"))
            self.assertNotIn("--lang", read(f))


if __name__ == "__main__":
    unittest.main()
