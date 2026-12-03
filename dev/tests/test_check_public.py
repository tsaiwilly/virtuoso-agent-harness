"""dev/check_public.py: nothing private reaches a public release.

Lines holding a bad string carry the allow marker, so this file scans clean itself.
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))

import check_public  # noqa: E402
from check_public import RULES, load_names, load_patterns, main, scan_text, scan_tree  # noqa: E402

# invented example patterns
PATTERNS = (r"\bexamplefab\b", r"\bzzlib99\w*", r"\(\w+ & \w+, \w+ \d{4}\)")


def rules(text, names=(), patterns=()):
    return [r for _, r in scan_text(text, names, patterns)]


class TestScanText(unittest.TestCase):
    def test_public_rules_are_generic(self):
        self.assertEqual([name for name, _ in RULES], ["private-ip", "private-key", "citation"])

    def test_each_rule_fires(self):
        cases = {
            "host 192.168.7.9": "private-ip",  # public-scan: allow (test fixture)
            "host 10.20.30.40": "private-ip",  # public-scan: allow (test fixture)
            "host 172.20.1.2": "private-ip",  # public-scan: allow (test fixture)
            "C:\\Users\\bob\\x": "user-path",  # public-scan: allow (test fixture)
            "/home/bob/w": "user-path",  # public-scan: allow (test fixture)
            "-----BEGIN OPENSSH PRIVATE KEY-----": "private-key",  # public-scan: allow (test fixture)
            "a@corp.com": "email",  # public-scan: allow (test fixture)
        }
        for text, rule in cases.items():
            self.assertIn(rule, rules(text), text)

    def test_citations_fire(self):
        for text in ("Doe et al. showed", "see arXiv:2301.00001", "https://doi.org/10.1000/x"):  # public-scan: allow (test fixture)
            self.assertIn("citation", rules(text), text)

    def test_neutral_engineering_terms_pass(self):
        for ok in ("Morris elementary effects", "Monticelli class-AB stage", "classic", "examplefab kit", "zzlib99gp",
                   "(Doe & Roe, Journal 2023)"):
            self.assertEqual(scan_text(ok), [], ok)

    def test_placeholders_and_neutral_names_pass(self):
        for ok in ("/home/user/x", "/home/<user>/x", "C:\\Users\\<user>\\x", "C:\\Users\\you\\x",
                   "x@example.com", "noreply@corp.com", "nmos_core w=1u", "pmos_core",
                   "10.5 dB at 192 MHz", "version 1.10.2.3a",
                   '"# notes\\n@AGENTS.md\\n"', "see x@design_flow.py", "a@config.json"):
            self.assertEqual(scan_text(ok), [], ok)

    def test_home_without_trailing_slash(self):
        for text in ("cd /home/bob", "path=/home/bob", "ls /home/bob/w"):  # public-scan: allow (test fixture)
            self.assertIn("user-path", rules(text), text)

    def test_macos_users_path(self):
        for text in ("open /Users/bob", "/Users/bob/Library/x"):  # public-scan: allow (test fixture)
            self.assertIn("user-path", rules(text), text)
        # URL paths and prose are not home directories
        for ok in ("https://example.com/home/bob", "GET /users/42", "see /Users/<you>/", "/Users/"):
            self.assertEqual(scan_text(ok), [], ok)

    def test_placeholder_home_allowed(self):
        for ok in ("/home/alice", "/home/alice/x", "/Users/alice", "/home/<name>", "/Users/<you>/x", "/home/user"):
            self.assertEqual(scan_text(ok), [], ok)

    def test_line_numbers(self):
        self.assertEqual(scan_text("fine\nfine\na@corp.com\n"), [(3, "email")])  # public-scan: allow (test fixture)

    def test_private_names_from_file(self):
        self.assertEqual(scan_text("built for ACME-Lab", names=("acme-lab",)), [(1, "private-name")])
        self.assertEqual(scan_text("built for acme-labs", names=("acme-lab",)), [])

    def test_private_patterns(self):
        for text in ("an examplefab kit", "ExampleFab", "cells from zzlib99gp", "(Doe & Roe, Journal 2023)"):
            self.assertEqual(scan_text(text, patterns=PATTERNS), [(1, "private-pattern")], text)
        for ok in ("examplefabs", "zzlib98", "Doe and Roe, 2023"):
            self.assertEqual(scan_text(ok, patterns=PATTERNS), [], ok)
        self.assertEqual(rules("examplefab at a@corp.com", patterns=PATTERNS), ["private-pattern", "email"])  # public-scan: allow (test fixture)

    def test_allow_marker(self):
        self.assertEqual(scan_text("mail a@corp.com  # public-scan: allow (test fixture)"), [])
        self.assertEqual(scan_text("examplefab  # public-scan: allow (test fixture)", patterns=PATTERNS), [])


class TestLoadPatterns(unittest.TestCase):
    def test_comments_blank_lines_and_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "patterns.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("# a comment\n\n  \\bexamplefab\\b  \n\\bzzlib99\\w*\n")
            loaded = load_patterns(path)
        self.assertEqual(len(loaded), 2)
        self.assertTrue(loaded[0].search("EXAMPLEFAB"))
        self.assertTrue(loaded[1].search("zzlib99gp"))

    def test_bad_pattern_names_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "patterns.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("# fine\nok\n(unclosed\n")
            with self.assertRaises(ValueError) as cm:
                load_patterns(path)
            self.assertIn("patterns.txt:3", str(cm.exception))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--root", tmp, "--patterns", path]), 2)
            self.assertIn("patterns.txt:3", out.getvalue())

    def test_names_file_may_start_with_a_byte_order_mark(self):
        """Some Windows editors save UTF-8 with a BOM; it must not hide the first name."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "names.txt")
            with open(path, "w", encoding="utf-8-sig") as fh:
                fh.write("acme-lab\n# comment\nzz-corp\n")
            self.assertEqual(load_names(path), ("acme-lab", "zz-corp"))

    def test_missing_list_file_is_a_plain_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nowhere.txt")
            for loader in (load_names, load_patterns):
                with self.assertRaises(ValueError) as cm:
                    loader(missing)
                self.assertIn("nowhere.txt", str(cm.exception))
            for flag in ("--names", "--patterns"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(main(["--root", tmp, flag, missing]), 2, flag)
                self.assertTrue(out.getvalue().startswith("error: ") and "nowhere.txt" in out.getvalue(), out.getvalue())


class TestScanTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, data):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        mode = "wb" if isinstance(data, bytes) else "w"
        with open(path, mode, **({} if isinstance(data, bytes) else {"encoding": "utf-8"})) as fh:
            fh.write(data)

    def test_reports_relative_paths_and_skips_ignored(self):
        bad = "a@corp.com\n"  # public-scan: allow (test fixture)
        self.write("docs/a.md", "ok\n" + bad)
        self.write("node_modules/p/x.js", bad)
        self.write("dist/x.txt", bad)
        self.write(".git/config", bad)
        self.write("img/x.png", bad.encode())
        self.write("bin/blob.dat", b"\x00\x01" + bad.encode())
        self.write("中文/說明.md", bad)
        self.assertEqual(scan_tree(self.root), ["docs/a.md:2: email", "中文/說明.md:1: email"])

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_files_git_ignores_are_not_scanned(self):
        bad = "examplefab\n"
        subprocess.run(["git", "init", "-q", self.root], check=True, capture_output=True)
        os.makedirs(os.path.join(self.root, ".git", "info"), exist_ok=True)
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a", encoding="utf-8") as fh:
            fh.write("\nworkspace/\n")
        self.write(".gitignore", "*.log\n")
        self.write("workspace/notes.md", bad)
        self.write("build.log", bad)
        self.write("docs/new.md", bad)                 # untracked but not ignored: still scanned
        self.write("docs/sub/deep.md", bad)
        self.assertEqual(scan_tree(self.root, patterns=PATTERNS),
                         ["docs/new.md:1: private-pattern", "docs/sub/deep.md:1: private-pattern"])
        self.assertEqual(scan_tree(os.path.join(self.root, "docs"), patterns=PATTERNS),
                         ["new.md:1: private-pattern", "sub/deep.md:1: private-pattern"])

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_ignored_root_is_walked_in_full(self):
        """A root that git ignores, itself or through a parent folder, was asked for by name: read every file in it."""
        bad = "a@corp.com\n"  # public-scan: allow (test fixture)
        subprocess.run(["git", "init", "-q", self.root], check=True, capture_output=True)
        os.makedirs(os.path.join(self.root, ".git", "info"), exist_ok=True)
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a", encoding="utf-8") as fh:
            fh.write("\nworkspace/\n")
        self.write(".gitignore", "dist/\n*.log\n")
        self.write("dist/unzipped/a.md", bad)          # an unpacked release under an ignored folder
        self.write("dist/unzipped/sub/b.log", bad)     # ignored twice over, still read
        self.write("workspace/notes.md", bad)
        self.write("docs/ok.md", "fine\n")
        self.assertEqual(scan_tree(self.root), [])     # the whole repo: what git would commit
        self.assertEqual(scan_tree(os.path.join(self.root, "dist", "unzipped")), ["a.md:1: email", "sub/b.log:1: email"])
        self.assertEqual(scan_tree(os.path.join(self.root, "dist")),
                         ["unzipped/a.md:1: email", "unzipped/sub/b.log:1: email"])
        self.assertEqual(scan_tree(os.path.join(self.root, "workspace")), ["notes.md:1: email"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--root", os.path.join(self.root, "dist", "unzipped")]), 1)
        self.assertIn("a.md:1: email", out.getvalue())
        self.assertIn("public scan: 2 finding(s)", out.getvalue())

    def test_no_file_scanned_is_an_error(self):
        """A privacy gate that read nothing must not report success."""
        os.makedirs(os.path.join(self.root, "empty"))
        self.write("binary/x.png", b"\x89PNG")
        for root in (os.path.join(self.root, "empty"), os.path.join(self.root, "binary"), os.path.join(self.root, "missing")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--root", root]), 2, root)
            self.assertIn("error: no file to scan", out.getvalue())
            self.assertNotIn("0 findings", out.getvalue())

    def test_cli_exit_codes(self):
        self.write("a.md", "clean\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--root", self.root]), 0)
        self.assertEqual(out.getvalue().strip(), "public scan: 0 findings in 1 files")
        self.write("b.md", "Acme-Lab\n")
        self.write("c.md", "an ExampleFab kit\n")
        side = os.path.join(self.root, "..", os.path.basename(self.root) + "-")
        names, patterns = side + "names.txt", side + "patterns.txt"
        with open(names, "w", encoding="utf-8") as fh:
            fh.write("# comment\n\nacme-lab\n")
        with open(patterns, "w", encoding="utf-8") as fh:
            fh.write("# comment\n\n\\bexamplefab\\b\n")
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--root", self.root, "--names", names]), 1)
            self.assertIn("b.md:1: private-name", out.getvalue())
            self.assertNotIn("c.md", out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["--root", self.root, "--names", names, "--patterns", patterns]), 1)
            self.assertIn("b.md:1: private-name", out.getvalue())
            self.assertIn("c.md:1: private-pattern", out.getvalue())
        finally:
            os.remove(names)
            os.remove(patterns)

    def test_one_scan_asks_git_for_the_file_list_once(self):
        self.write("a.md", "clean\n")
        self.write("b.md", "mail a@corp.com\n")  # public-scan: allow (test fixture)
        real, calls = check_public._git_listed, []
        with mock.patch.object(check_public, "_git_listed", lambda root: calls.append(root) or real(root)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--root", self.root]), 1)
        self.assertEqual(len(calls), 1, calls)
        self.assertIn("b.md:1: email", out.getvalue())

    def test_repo_is_clean(self):
        self.assertEqual(scan_tree(REPO), [])


if __name__ == "__main__":
    unittest.main()
