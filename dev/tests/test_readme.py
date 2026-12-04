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

    def test_in_page_links_resolve(self):
        """Every #link in a README lands on an explicit anchor or on a heading's GitHub anchor."""
        for f in FILES:
            text = read(f)
            anchors = set(re.findall(r'<a (?:id|name)="([^"]+)"', text))
            for heading in re.findall(r"^#{1,6} (.+)$", text, re.M):
                anchors.add(re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-"))
            links = re.findall(r"\]\(#([^)]+)\)", text) + re.findall(r'href="#([^"]+)"', text)
            for link in links:
                self.assertIn(link, anchors, (f, link))

    def test_quick_start_ways_link_to_their_sections(self):
        """The Quick start table links each way to its numbered section, which carries the matching anchor."""
        for f, word, title in (("README.md", "way", "Quick start"), ("README.zh-TW.md", "方式", "快速開始")):
            text = read(f)
            section = text.split("\n## %s\n" % title, 1)[1].split("\n### ", 1)[0]
            cells = " ".join(line for line in section.splitlines() if line.startswith("|"))
            self.assertIn(word, cells, f)
            self.assertNotIn(word + " ", re.sub(r"\[%s \d\]\(#way-\d\)" % word, "", cells), f)    # no plain "way N"
            for n in sorted(set(re.findall(r"\[%s (\d)\]\(#way-\1\)" % word, cells))):
                self.assertRegex(text, r'<a id="way-%s"></a>\n### %s\. ' % (n, n), (f, n))
            self.assertEqual(sorted(set(re.findall(r"#way-(\d)", cells))), ["1", "2", "3", "4"], f)

    def test_commands_named_in_readme_exist(self):
        for f in FILES:
            for flag in re.findall(r"install_skills\.py (skills|rules)", read(f)):
                self.assertIn(flag, ("skills", "rules"))
            self.assertNotIn("--lang", read(f))


if __name__ == "__main__":
    unittest.main()
