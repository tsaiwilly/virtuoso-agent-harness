"""docs/en and docs/zh-TW, CONTRIBUTING and SECURITY.md: paired outlines, cross links, statuses and links; the
issue form, pull request template and dependabot settings under .github/."""
from __future__ import annotations

import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
DOCS_EN = os.path.join(REPO, "docs", "en")
DOCS_ZH = os.path.join(REPO, "docs", "zh-TW")
DOC_NAMES = {"install.md", "architecture.md", "faq.md", "verification.md"}
STATUSES = ("verified offline", "verified on Windows and Linux", "verified on Windows", "verified on Linux",
            "needs a real run", "needs a live Virtuoso")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"^```.*?^```", re.M | re.S)


def read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def count_h2(text: str) -> int:
    return len(re.findall(r"^## ", FENCE.sub("", text), re.M))


def links_to(path: str, text: str) -> set:
    """Where the relative links in text point, as normalised absolute paths (anchors dropped)."""
    out = set()
    for target in LINK.findall(text):
        if re.match(r"[a-z]+:", target) or target.startswith("#"):
            continue
        out.add(os.path.normcase(os.path.normpath(os.path.join(os.path.dirname(path), target.split("#")[0]))))
    return out


def table_rows(text: str) -> list:
    """The body rows of the first Markdown table, as lists of cell texts."""
    rows = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")]
    body = [r for r in rows[1:] if not re.fullmatch(r"\|[\s:|-]+\|", r)]
    return [[c.strip() for c in r.strip("|").split("|")] for r in body]


class TestDocs(unittest.TestCase):
    def assert_pair(self, en_path: str, zh_path: str) -> None:
        en, zh = read(en_path), read(zh_path)
        self.assertGreaterEqual(count_h2(en), 2, en_path)
        self.assertEqual(count_h2(en), count_h2(zh), (en_path, zh_path))
        top = lambda text: "\n".join(text.splitlines()[:4])   # noqa: E731 - the link sits right under the title
        self.assertIn(os.path.normcase(zh_path), links_to(en_path, top(en)), en_path)
        self.assertIn(os.path.normcase(en_path), links_to(zh_path, top(zh)), zh_path)

    def test_docs_pairs_match(self):
        en, zh = set(os.listdir(DOCS_EN)), set(os.listdir(DOCS_ZH))
        self.assertEqual(en, zh)
        self.assertTrue(DOC_NAMES <= en, DOC_NAMES - en)
        for name in sorted(en):
            self.assert_pair(os.path.join(DOCS_EN, name), os.path.join(DOCS_ZH, name))

    def test_contributing_pair(self):
        self.assert_pair(os.path.join(REPO, "CONTRIBUTING.md"), os.path.join(REPO, "CONTRIBUTING.zh-TW.md"))

    def test_security_policy(self):
        path = os.path.join(REPO, "SECURITY.md")
        self.assertTrue(os.path.isfile(path))
        text = read(path)
        self.assertIn("private vulnerability reporting", text.lower())
        self.assertNotIn("@", text)                                   # no e-mail address of anyone

    def test_verification_statuses(self):
        counts = []
        for folder in (DOCS_EN, DOCS_ZH):
            text = read(os.path.join(folder, "verification.md"))
            rows = table_rows(text)
            self.assertTrue(rows, folder)
            statuses = [row[-1].strip("`").strip() for row in rows]
            for status in statuses:
                self.assertIn(status, STATUSES, folder)
            for needed in ("needs a live Virtuoso", "needs a real run"):
                self.assertIn(needed, statuses, folder)
            counts.append(len(rows))
            # every status is defined once, as a list item before the table
            defined = re.findall(r"(?m)^- `([^`]+)`", text.split("\n|", 1)[0])
            self.assertEqual(sorted(defined), sorted(STATUSES), folder)
        self.assertEqual(counts[0], counts[1])

    def test_verification_rows_pair_up(self):
        en = [row[-1] for row in table_rows(read(os.path.join(DOCS_EN, "verification.md")))]
        zh = [row[-1] for row in table_rows(read(os.path.join(DOCS_ZH, "verification.md")))]
        self.assertEqual(en, zh)                                     # same status, row by row

    def test_verification_names_real_tests(self):
        tests = set(os.listdir(HERE))
        for folder in (DOCS_EN, DOCS_ZH):
            for row in table_rows(read(os.path.join(folder, "verification.md"))):
                for name in re.findall(r"\btest_\w+\.py\b", " ".join(row)):
                    self.assertIn(name, tests, (folder, row[0]))

    def test_relative_links_resolve(self):
        files = [os.path.join(REPO, f) for f in ("CONTRIBUTING.md", "CONTRIBUTING.zh-TW.md", "SECURITY.md",
                                                 "README.md", "README.zh-TW.md")]
        files += [os.path.join(d, f) for d in (DOCS_EN, DOCS_ZH) for f in sorted(os.listdir(d))]
        for path in files:
            for target in links_to(path, read(path)):
                self.assertTrue(os.path.exists(target), (path, target))

    def test_readmes_link_the_docs(self):
        for name, docs in (("README.md", "docs/en/"), ("README.zh-TW.md", "docs/zh-TW/")):
            text = read(os.path.join(REPO, name))
            for needle in ("(" + docs, "(SECURITY.md)"):
                self.assertTrue(needle in text, (name, needle))      # assertIn would print the whole README
        self.assertTrue("(CONTRIBUTING.md)" in read(os.path.join(REPO, "README.md")))
        self.assertTrue("(CONTRIBUTING.zh-TW.md)" in read(os.path.join(REPO, "README.zh-TW.md")))


class TestGithubFiles(unittest.TestCase):
    """The issue form, the pull request template and dependabot under .github/."""

    def github(self, *parts):
        return read(os.path.join(REPO, ".github", *parts))

    def test_pull_request_template_has_the_contributing_checks(self):
        checks = re.findall(r"(?m)^python -X utf8 .+$", read(os.path.join(REPO, "CONTRIBUTING.md")))
        self.assertEqual(len(checks), 4)
        template = self.github("pull_request_template.md")
        for check in checks:
            self.assertIn(check, template)
        self.assertIn("What I could not verify", template)

    def test_bug_report_form(self):
        form = self.github("ISSUE_TEMPLATE", "bug_report.yml")
        for label in ("What you ran", "Output", "OS", "Python version", "Agent"):
            self.assertRegex(form, rf"(?m)^      label: {label}$")
        self.assertRegex(form, r"(?m)^        - label: I replaced host names, account names, paths and passwords with "
                               r"placeholders and removed design data\.\n          required: true$")

    def test_security_reports_go_to_private_advisories(self):
        config = self.github("ISSUE_TEMPLATE", "config.yml")
        self.assertRegex(config, r"(?m)^blank_issues_enabled: true$")
        self.assertIn("url: https://github.com/tsaiwilly/virtuoso-agent-harness/security/advisories/new", config)

    def test_dependabot_updates_the_actions_monthly(self):
        text = self.github("dependabot.yml")
        self.assertRegex(text, r"(?m)^  - package-ecosystem: github-actions$")
        self.assertRegex(text, r"(?m)^      interval: monthly$")


if __name__ == "__main__":
    unittest.main()
