"""dev/build_release.py: the skills-only zip holds the committed public files and nothing private."""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import unittest
import zipfile

import tempfiles

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))

from build_release import build, main  # noqa: E402

PARTS = ("skills", "templates", "integrations", "installer", "tools", "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "README.zh-TW.md",
         "docs", "CONTRIBUTING.md", "CONTRIBUTING.zh-TW.md", "SECURITY.md", "CHANGELOG.md")
TOP = "virtuoso-agent-harness-skills-0.1.0/"


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class TestBuildRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfiles.mkdtemp()

    def tearDown(self):
        tempfiles.remove(self.tmp)              # the test repos hold read-only git objects

    def copy_repo(self):
        root = os.path.join(self.tmp, "repo")
        for part in PARTS:
            src = os.path.join(REPO, part)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(root, part), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif os.path.isfile(src):
                os.makedirs(root, exist_ok=True)
                shutil.copy(src, os.path.join(root, part))
        return root

    def run_main(self, *args):
        """build_release.main(args) with its printed lines captured: (exit code, printed text)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main(list(args))
        return code, out.getvalue()

    def git(self, root, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=root,
                              check=True, capture_output=True, text=True).stdout

    def commit_all(self, root):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-q", "-m", "x")

    def committed_repo(self, mutate=None):
        """A throwaway git repo holding the release parts (after mutate(root)), everything committed."""
        root = self.copy_repo()
        if mutate:
            mutate(root)
        self.git(root, "init", "-q")
        self.commit_all(root)
        return root

    def tiny_repo(self):
        root = os.path.join(self.tmp, "tiny")
        for rel, data in (("skills/s/SKILL.md", "# s\n"), ("skills/s/run.sh", "echo hi\n"), ("templates/t.md", "t\n"),
                          ("integrations/i.txt", "i\n"), ("installer/__main__.py", "pass\n"),
                          ("tools/install_skills.py", "pass\n"), ("LICENSE", "MIT\n"), ("THIRD_PARTY_NOTICES.md", "n\n")):
            full = os.path.join(root, *rel.split("/"))
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="") as fh:
                fh.write(data)
        self.git(root, "init", "-q")
        self.commit_all(root)
        return root

    def test_zip_contents(self):
        path = build(self.committed_repo(), "0.1.0", os.path.join(self.tmp, "dist"))
        self.assertEqual(os.path.basename(path), "virtuoso-agent-harness-skills-0.1.0.zip")
        with zipfile.ZipFile(path) as z:
            raw = z.namelist()
        for name in raw:
            self.assertTrue(name.startswith(TOP), name)
        names = [n[len(TOP):] for n in raw]
        for must in ("skills/analog-design-methodology/SKILL.md", "skills/vnc-connect/setup_vnc.py", "tools/install_skills.py",
                     "templates/AGENTS.template.md", "templates/starters.en.json", "templates/starters.zh-TW.json",
                     "integrations/opencode/design-flow/index.ts", "LICENSE", "THIRD_PARTY_NOTICES.md",
                     "docs/en/install.md", "docs/zh-TW/install.md", "CONTRIBUTING.md", "CONTRIBUTING.zh-TW.md", "SECURITY.md",
                     "CHANGELOG.md"):
            self.assertIn(must, names)
        for name in names:
            self.assertFalse(name.startswith(("dev/", "console-src/", "hooks/", ".")), name)
            self.assertFalse(name.endswith(".pyc") or "__pycache__" in name, name)
            self.assertNotIn("\\", name)
        self.assertEqual(names, sorted(names))

    def test_zip_ships_installer(self):
        path = build(self.committed_repo(), "0.1.0", os.path.join(self.tmp, "dist"))
        with zipfile.ZipFile(path) as z:
            names = [n[len(TOP):] for n in z.namelist()]
        for must in ("installer/__main__.py", "installer/vbsetup/cli.py", "installer/vbsetup/i18n/zh-TW.json",
                     "installer/README.md"):
            self.assertIn(must, names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith(".pyc")])

    def test_same_input_same_zip(self):
        root = self.committed_repo()
        a = build(root, "0.1.0", os.path.join(self.tmp, "a"))
        b = build(root, "0.1.0", os.path.join(self.tmp, "b"))
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())

    def test_refuses_on_privacy_finding(self):
        def mutate(r):
            card = os.path.join(r, "skills", "virtuoso-control", "SKILL.md")
            with open(card, "a", encoding="utf-8") as fh:
                fh.write("\nhost 192.168.7.9\n")  # public-scan: allow (test fixture)
        root = self.committed_repo(mutate)
        out = os.path.join(self.tmp, "dist")
        with self.assertRaises(RuntimeError) as cm:
            build(root, "0.1.0", out)
        self.assertIn("skills/virtuoso-control/SKILL.md", str(cm.exception))
        self.assertFalse(os.path.exists(out) and os.listdir(out))

    def test_refuses_on_private_name(self):
        def mutate(r):
            with open(os.path.join(r, "templates", "AGENTS.template.md"), "a", encoding="utf-8") as fh:
                fh.write("\nbuilt at Acme-Lab\n")
        root = self.committed_repo(mutate)
        with self.assertRaises(RuntimeError):
            build(root, "0.1.0", os.path.join(self.tmp, "dist"), names=("acme-lab",))

    def test_refuses_on_private_pattern(self):
        root = self.tiny_repo()
        with open(os.path.join(root, "templates", "t.md"), "a", encoding="utf-8") as fh:
            fh.write("cells from zzlib99gp\n")
        self.commit_all(root)
        out = os.path.join(self.tmp, "dist")
        with self.assertRaises(RuntimeError) as cm:
            build(root, "0.1.0", out, patterns=(r"\bzzlib99\w*",))
        self.assertIn("templates/t.md:2: private-pattern", str(cm.exception))
        self.assertFalse(os.path.exists(out) and os.listdir(out))
        patterns = os.path.join(self.tmp, "patterns.txt")
        with open(patterns, "w", encoding="utf-8") as fh:
            fh.write("# invented\n\\bZZLIB99\\w*\n")
        code, printed = self.run_main("--version", "0.1.0", "--out", out, "--root", root, "--patterns", patterns)
        self.assertEqual((code, "templates/t.md:2: private-pattern" in printed), (1, True), printed)
        code, printed = self.run_main("--version", "0.1.0", "--out", out, "--root", root)
        self.assertEqual((code, printed.startswith("wrote ")), (0, True), printed)

    def test_missing_part_is_an_error(self):
        root = self.committed_repo(lambda r: os.remove(os.path.join(r, "LICENSE")))
        with self.assertRaises(RuntimeError):
            build(root, "0.1.0", os.path.join(self.tmp, "dist"))

    def test_untracked_files_never_shipped(self):
        root = self.tiny_repo()
        with open(os.path.join(root, "skills", "s", "scratch.txt"), "w") as fh:
            fh.write("scratch\n")
        with open(os.path.join(root, "notes.md"), "w") as fh:
            fh.write("n\n")
        path = build(root, "0.1.0", os.path.join(self.tmp, "dist"))
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        self.assertIn(TOP + "skills/s/SKILL.md", names)
        self.assertFalse([n for n in names if "scratch" in n or "notes" in n], names)

    def test_refuses_dirty_and_removes_stale_zip(self):
        root = self.tiny_repo()
        out = os.path.join(self.tmp, "dist")
        os.makedirs(out)
        stale = os.path.join(out, "virtuoso-agent-harness-skills-0.1.0.zip")
        with open(stale, "wb") as fh:
            fh.write(b"old")
        with open(os.path.join(root, "templates", "t.md"), "a") as fh:
            fh.write("changed\n")
        with self.assertRaises(RuntimeError) as cm:
            build(root, "0.1.0", out)
        self.assertIn("templates/t.md", str(cm.exception))
        self.assertFalse(os.path.exists(stale))
        with open(stale, "wb") as fh:
            fh.write(b"old")
        code, printed = self.run_main("--version", "0.1.0", "--out", out, "--root", root)
        self.assertEqual((code, "templates/t.md" in printed), (1, True), printed)
        self.assertFalse(os.path.exists(stale))

    def test_refuses_outside_git(self):
        root = os.path.join(self.tmp, "plain")
        os.makedirs(root)
        with self.assertRaises(RuntimeError):
            build(root, "0.1.0", os.path.join(self.tmp, "dist"))
        code, printed = self.run_main("--version", "0.1.0", "--out", os.path.join(self.tmp, "dist"), "--root", root)
        self.assertEqual((code, "git" in printed), (1, True), printed)

    def test_top_level_folder_and_unix_modes(self):
        root = self.tiny_repo()
        path = build(root, "0.1.0", os.path.join(self.tmp, "dist"))
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
        self.assertTrue(infos)
        for i in infos:
            self.assertTrue(i.filename.startswith(TOP), i.filename)
            self.assertEqual(i.create_system, 3)
            self.assertEqual(i.date_time, (2026, 1, 1, 0, 0, 0))
        modes = {i.filename[len(TOP):]: i.external_attr >> 16 for i in infos}
        self.assertEqual(modes["skills/s/run.sh"], 0o100755)
        self.assertEqual(modes["skills/s/SKILL.md"], 0o100644)

    def test_zip_bytes_platform_independent(self):
        """The zip carries the committed (LF) bytes even when the worktree copy holds CRLF, as on a Windows checkout."""
        root = self.tiny_repo()
        with open(os.path.join(root, ".gitattributes"), "w", newline="") as fh:
            fh.write("* text=auto eol=lf\n")
        self.commit_all(root)
        clean = build(root, "0.1.0", os.path.join(self.tmp, "a"))
        # model a stat-clean index entry that git status never re-reads
        self.git(root, "update-index", "--assume-unchanged", "skills/s/SKILL.md", "skills/s/run.sh", "LICENSE")
        for rel in ("skills/s/SKILL.md", "skills/s/run.sh", "LICENSE"):
            full = os.path.join(root, *rel.split("/"))
            with open(full, "rb") as fh:
                data = fh.read()
            with open(full, "wb") as fh:
                fh.write(data.replace(b"\n", b"\r\n"))
        crlf = build(root, "0.1.0", os.path.join(self.tmp, "b"))
        with open(clean, "rb") as fa, open(crlf, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())
        with zipfile.ZipFile(crlf) as z:
            for i in z.infolist():
                self.assertNotIn(b"\r", z.read(i), i.filename)

    def test_scan_and_zip_use_committed_blob(self):
        """Worktree text that git status does not report must not change what is scanned or shipped."""
        root = self.tiny_repo()
        full = os.path.join(root, "LICENSE")
        self.git(root, "update-index", "--assume-unchanged", "LICENSE")  # a stat-clean entry that status never re-reads
        st = os.stat(full)
        with open(full, "wb") as fh:
            fh.write(b"XXX\n")
        os.utime(full, ns=(st.st_atime_ns, st.st_mtime_ns))
        path = build(root, "0.1.0", os.path.join(self.tmp, "dist"))
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.read(TOP + "LICENSE"), b"MIT\n")

    def test_refuses_staged_only_change(self):
        root = self.tiny_repo()
        with open(os.path.join(root, "templates", "t.md"), "a") as fh:
            fh.write("staged\n")
        self.git(root, "add", "templates/t.md")
        with self.assertRaises(RuntimeError) as cm:
            build(root, "0.1.0", os.path.join(self.tmp, "dist"))
        self.assertIn("templates/t.md", str(cm.exception))

    def test_refuses_deleted_tracked_file(self):
        root = self.tiny_repo()
        os.remove(os.path.join(root, "templates", "t.md"))
        with self.assertRaises(RuntimeError) as cm:
            build(root, "0.1.0", os.path.join(self.tmp, "dist"))
        self.assertIn("templates/t.md", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
