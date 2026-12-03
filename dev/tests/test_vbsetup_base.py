"""vbsetup skeleton: message catalogs, runner, paths, atomic file writes, entry points."""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import vbsetup_fakes as fakes
from vbsetup_fakes import FakeRunner, temp_home

from vbsetup.core import paths
from vbsetup.core.fsutil import reject_linked_ancestors, unique_backup_path, write_atomic_with_backup
from vbsetup.core.messages import Msg, VbError, detect_lang, load_catalog, render, save_lang
from vbsetup.core.paths import bridge_exe, venv_python
from vbsetup.core.runner import Result, Runner, _merge_env

INSTALLER = fakes.INSTALLER
# Traditional Chinese wordings the docs replaced; the docs say agent, 用戶端, 安裝工具 and 結束代碼.
OLD_ZH_TERMS = ("客戶端", "無後綴", "套件管理員", "安裝程式", "安裝 Skills", "AI 代理", "外掛", "結束碼")


def used_codes():
    """String literals passed as the first argument of Msg(...) or VbError(...) in the installer source."""
    found = set()
    for path in Path(INSTALLER, "vbsetup").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and node.args:
                f = node.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                first = node.args[0]
                if name in ("Msg", "VbError") and isinstance(first, ast.Constant) and isinstance(first.value, str):
                    found.add(first.value)
    return found


def missing_codes():
    en = load_catalog("en")
    return sorted(c for c in used_codes() if c not in en)


class TestCatalogs(unittest.TestCase):
    def test_catalogs_have_identical_keys(self):
        en, zh = load_catalog("en"), load_catalog("zh-TW")
        self.assertEqual(set(en), set(zh))

    def test_every_code_used_in_source_exists(self):
        self.assertEqual(missing_codes(), [])
        self.assertIn("run.timeout", used_codes())

    def test_zh_tw_uses_the_terms_of_the_docs(self):
        zh = load_catalog("zh-TW")
        for old in OLD_ZH_TERMS:
            self.assertEqual([k for k, v in zh.items() if old in v], [], old)
        self.assertTrue(zh["bridge.install_done"].startswith("bridge 用戶端"))
        self.assertTrue(zh["bridge.default_unconfirmed"].startswith("無法確認預設連線，因此沒有執行指令"))
        self.assertIn("這個安裝工具的 start", zh["profile.default_set"])

    def test_other_zh_tw_text_uses_the_same_terms(self):
        """The starter prompts, the overview page and the Chinese docs use the catalog's terms too."""
        repo = Path(INSTALLER).parent
        files = [repo / "templates" / "starters.zh-TW.json", repo / "index.html", repo / "README.zh-TW.md",
                 *sorted((repo / "docs" / "zh-TW").glob("*.md"))]
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertEqual([old for old in OLD_ZH_TERMS if old in text], [], path.name)

    def test_faq_quotes_the_old_python_hint(self):
        for lang in ("en", "zh-TW"):
            cat = load_catalog(lang)
            quote = (cat["prereq.python_old"].format(version="3.6") + "\n"
                     + cat["prereq.hint_python"].format(cmd="sudo dnf install python39") + "\n")
            faq = Path(INSTALLER, "..", "docs", lang, "faq.md").read_text(encoding="utf-8")
            self.assertTrue(quote in faq, (lang, quote))             # assertIn would print the whole FAQ

    def test_render_falls_back_to_english_then_code(self):
        self.assertEqual(render(Msg("profile.bad_name", "error", {"name": "x"}), "en"),
                         load_catalog("en")["profile.bad_name"].format(name="x"))
        self.assertIn("「x」", render(Msg("profile.bad_name", "error", {"name": "x"}), "zh-TW"))
        self.assertEqual(render(Msg("no.such.code"), "zh-TW"), "no.such.code")
        # unknown language uses English
        self.assertEqual(load_catalog("fr"), load_catalog("en"))

    def test_render_uses_english_when_language_lacks_the_key(self):
        from vbsetup.core import messages
        messages._cache["zh-TW"] = {}
        try:
            self.assertEqual(render(Msg("fs.link_refused", "error", {"path": "p"}), "zh-TW"),
                             load_catalog("en")["fs.link_refused"].format(path="p"))
        finally:
            messages._cache.pop("zh-TW", None)

    def test_vberror_accepts_code_or_msg(self):
        e = VbError("fs.link_refused", {"path": "p"})
        self.assertEqual(e.msg, Msg("fs.link_refused", "error", {"path": "p"}))
        self.assertEqual(str(e), render(e.msg, "en"))
        e2 = VbError(Msg("fs.link_refused", "error", {"path": "q"}))
        self.assertIn("q", str(e2))
        self.assertEqual(VbError("fs.link_refused").msg.params, {})

    def test_detect_lang_env_beats_settings_beats_locale(self):
        with temp_home():
            self.assertEqual(detect_lang({"VBSETUP_LANG": "zh-TW"}), "zh-TW")
            self.assertEqual(detect_lang({"LANG": "zh_TW.UTF-8"}), "zh-TW")
            save_lang("zh-TW")
            self.assertEqual(detect_lang({}), "zh-TW")
            self.assertEqual(detect_lang({"VBSETUP_LANG": "en", "LANG": "zh_TW.UTF-8"}), "en")
            save_lang("en")
            self.assertEqual(detect_lang({"LANG": "zh_TW.UTF-8"}), "en")
            with open(paths.settings_file(), "w", encoding="utf-8") as fh:
                fh.write("not json")
            self.assertEqual(detect_lang({"LC_ALL": "zh_CN.UTF-8"}), "zh-TW")
            self.assertEqual(detect_lang({"LANG": "de_DE.UTF-8"}), "en")

    def test_detect_lang_survives_locale_failure(self):
        import locale
        from unittest import mock
        with temp_home():
            with mock.patch.object(locale, "getlocale", side_effect=ValueError("bad")):
                self.assertEqual(detect_lang({}), "en")
            with mock.patch.object(locale, "getlocale", return_value=(None, None)):
                self.assertEqual(detect_lang({}), "en")


class TestFsutil(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vbfs ")
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)

    def test_backup_name_and_atomic_replace(self):
        target = Path(self.tmp, "x.env")
        self.assertIsNone(write_atomic_with_backup(target, "A=1\r\n"))
        self.assertEqual(target.read_bytes(), b"A=1\r\n")
        backup = write_atomic_with_backup(target, "B=2\r\nC=3\n")
        self.assertEqual(backup.read_bytes(), b"A=1\r\n")
        self.assertEqual(target.read_bytes(), b"B=2\r\nC=3\n")
        self.assertRegex(backup.name, r"^x\.env\.bak-\d{8}-\d{6}-[0-9a-f]{8}$")
        self.assertEqual([p.name for p in Path(self.tmp).iterdir() if p.name.endswith(".tmp")], [])
        self.assertNotEqual(unique_backup_path(target), unique_backup_path(target))

    def test_atomic_write_has_no_bom(self):
        target = Path(self.tmp, "u.txt")
        write_atomic_with_backup(target, "é")
        self.assertEqual(target.read_bytes(), "é".encode("utf-8"))

    def test_atomic_write_refuses_symlink(self):
        real = Path(self.tmp, "real.txt")
        real.write_text("keep", encoding="utf-8")
        link = Path(self.tmp, "link.txt")
        try:
            os.symlink(real, link)
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("symlinks not available")
        with self.assertRaises(VbError) as cm:
            write_atomic_with_backup(link, "new")
        self.assertEqual(cm.exception.msg.code, "fs.link_refused")
        self.assertEqual(real.read_text(encoding="utf-8"), "keep")
        with self.assertRaises(VbError):
            reject_linked_ancestors(Path(link))
        reject_linked_ancestors(real)

    def test_failed_write_restores_original_and_leaves_no_temp_file(self):
        from unittest import mock
        target = Path(self.tmp, "f.env")
        target.write_text("old", encoding="utf-8")

        def broken(src, dst):
            raise OSError("boom")

        with mock.patch("vbsetup.core.fsutil.os.replace", side_effect=broken):
            with self.assertRaises(OSError):
                write_atomic_with_backup(target, "new")
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertEqual([p.name for p in Path(self.tmp).iterdir()], ["f.env"])

    def test_read_only_env_leaves_no_litter(self):
        import stat
        target = Path(self.tmp, ".env")
        target.write_text("old=1\n", encoding="utf-8")
        read_only = stat.S_IREAD if os.name == "nt" else 0o444
        os.chmod(target, read_only)
        self.addCleanup(os.chmod, target, stat.S_IREAD | stat.S_IWRITE)
        if os.name == "nt":
            with self.assertRaises(VbError) as cm:
                write_atomic_with_backup(target, "new=2\n")
            self.assertEqual(cm.exception.msg.code, "fs.target_read_only")
            self.assertEqual(cm.exception.msg.params["path"], str(target))
            self.assertEqual(target.read_text(encoding="utf-8"), "old=1\n")
            self.assertEqual([p.name for p in Path(self.tmp).iterdir()], [".env"])
        else:
            backup = write_atomic_with_backup(target, "new=2\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "new=2\n")
            self.assertEqual(os.stat(target).st_mode & 0o777, 0o444)
            self.assertEqual(backup.read_text(encoding="utf-8"), "old=1\n")

    def test_new_wording_is_in_both_catalogs(self):
        for lang in ("en", "zh-TW"):
            cat = load_catalog(lang)
            self.assertIn("--trust-fingerprint", cat["help.yes"])
            for cmd in ("start", "stop", "status", "doctor", "eval"):
                self.assertIn(cmd, cat["profile.default_set"])
            self.assertNotIn("VB_PROFILE", cat["profile.default_set"])
            self.assertIn("-p NAME", cat["profile.default_set"])
            self.assertIn("{path}", cat["fs.target_read_only"])
            self.assertNotIn("do not simply retry", cat["run.timeout"])
            self.assertNotIn("不要直接重試", cat["run.timeout"])

    def test_one_replace_onto_the_target_and_backup_is_a_copy(self):
        from unittest import mock
        target = Path(self.tmp, "c.cfg")
        target.write_bytes(b"old\n")
        real_replace = os.replace
        calls = []

        def spy(src, dst):
            calls.append(Path(dst))
            self.assertTrue(target.exists(), "the target was absent before the replace")
            return real_replace(src, dst)

        with mock.patch("vbsetup.core.fsutil.os.replace", side_effect=spy):
            backup = write_atomic_with_backup(target, "new\n")
        self.assertEqual(calls, [target])
        self.assertEqual(backup.read_bytes(), b"old\n")
        self.assertEqual(target.read_bytes(), b"new\n")

    def test_new_file_mode_rule(self):
        from vbsetup.core.fsutil import new_file_mode
        self.assertEqual(new_file_mode(None), 0o600)
        self.assertEqual(new_file_mode(0o100600), 0o600)
        self.assertEqual(new_file_mode(0o100664), 0o644)
        self.assertEqual(new_file_mode(0o100666), 0o644)
        self.assertEqual(new_file_mode(0o100640), 0o640)

    def test_temp_file_is_created_exclusively_with_the_mode_and_chmod_on_posix(self):
        from unittest import mock
        from vbsetup.core import fsutil
        real_open, real_chmod = os.open, os.chmod
        for nt in (False, True):
            opened, chmods = [], []

            def spy_open(path, flags, mode=0o777, *a, **kw):
                opened.append((flags, mode))
                return real_open(path, flags, mode, *a, **kw)

            def spy_chmod(path, mode, *a, **kw):
                if os.path.basename(str(path)).startswith(".vb-"):     # the temp file, not the backup copy
                    chmods.append(mode)
                return real_chmod(path, mode, *a, **kw)
            target = Path(self.tmp, "n%d.cfg" % nt)
            with mock.patch.object(fsutil.os, "open", side_effect=spy_open), \
                    mock.patch.object(fsutil.os, "chmod", side_effect=spy_chmod):
                write_atomic_with_backup(target, "a\n", nt=nt)
                old_mode = target.stat().st_mode
                write_atomic_with_backup(target, "b\n", nt=nt)
            self.assertEqual(len(opened), 2)
            for flags, _mode in opened:
                self.assertTrue(flags & os.O_EXCL and flags & os.O_CREAT, flags)
            # the temp file is always created writable; the final mode is applied after the replace
            self.assertEqual([m for _f, m in opened], [0o600, 0o600])
            self.assertEqual(chmods, [] if nt else [0o600, 0o600])
            if os.name != "nt" and not nt:
                self.assertEqual(target.stat().st_mode & 0o777, fsutil.new_file_mode(old_mode))
            self.assertEqual(target.read_bytes(), b"b\n")

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_umask_002_keeps_files_private(self):
        old_umask = os.umask(0o002)
        try:
            target = Path(self.tmp, "config")
            write_atomic_with_backup(target, "Host a\n")
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            write_atomic_with_backup(target, "Host b\n")
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            os.chmod(target, 0o664)
            write_atomic_with_backup(target, "Host c\n")
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        finally:
            os.umask(old_umask)


def fake_stats(links=(), modes=None, owners=None, default_uid=1000, gids=None, default_gid=100):
    """An lstat/stat pair over a made-up tree: links are symlinks, modes/owners/gids override folders.

    The default group (100) is a shared one; 1000 is the user's private group (see GROUPS).
    """
    import stat as st
    from types import SimpleNamespace
    links = {Path(p) for p in links}
    modes = {Path(k): v for k, v in (modes or {}).items()}
    owners = {Path(k): v for k, v in (owners or {}).items()}
    gids = {Path(k): v for k, v in (gids or {}).items()}

    def entry(p, mode):
        return SimpleNamespace(st_mode=mode, st_uid=owners.get(p, default_uid), st_gid=gids.get(p, default_gid))

    def lstat(p):
        p = Path(p)
        if p in links:
            return entry(p, st.S_IFLNK | 0o777)
        return entry(p, st.S_IFDIR | modes.get(p, 0o755))

    def stat_(p):
        p = Path(p)
        return entry(p, st.S_IFDIR | modes.get(p, 0o755))
    return lstat, stat_


def group(name, *members):
    from types import SimpleNamespace
    return SimpleNamespace(gr_name=name, gr_mem=list(members))


# The user is alice, uid 1000, primary group 1000. A user private group has the user's name and no other member.
GROUPS = {1000: group("alice"), 100: group("users", "alice", "bob"), 1001: group("alice2"),
          1002: group("alice", "alice"), 1003: group("alice", "bob")}


def lookup_group(gid):
    return GROUPS[gid]                    # KeyError for an unknown group, like grp.getgrgid


class TestInstallLocation(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="vbloc "))
        self.addCleanup(__import__("shutil").rmtree, str(self.root), True)
        self.home = self.root / "site" / "home" / "u"
        self.target = self.home / "virtuoso-toolkit" / "virtuoso-bridge-lite"

    def links(self, *links, nt=False, target=None, owners=None):
        from vbsetup.core.fsutil import reject_linked_ancestors
        lstat, _ = fake_stats(links=links, owners=owners)
        reject_linked_ancestors(target or self.target, nt=nt, home=self.home, lstat=lstat)

    def test_posix_symlink_at_or_above_home_is_allowed(self):
        self.links(self.root / "site")
        self.links(self.root / "site" / "home", self.home)

    def test_posix_symlink_below_home_is_refused(self):
        for link in (self.home / "virtuoso-toolkit", self.target):
            with self.assertRaises(VbError) as cm:
                self.links(link)
            self.assertEqual(cm.exception.msg.code, "fs.link_refused")
            self.assertEqual(cm.exception.msg.params, {"path": str(link)})

    def test_posix_outside_home_checks_every_component(self):
        with self.assertRaises(VbError):
            self.links(self.root / "opt", target=self.root / "opt" / "tk" / "virtuoso-bridge-lite")
        self.links(self.root / "site", target=self.root / "opt" / "tk" / "virtuoso-bridge-lite")

    def test_posix_root_owned_top_level_link_is_system_layout(self):
        """macOS has /var, /tmp and /etc as links owned by root at the top of the file system. Any other link is
        refused, a deeper one owned by root included (when the installer runs as root, its own links are root's)."""
        var = Path(os.path.abspath(os.sep)) / "var"
        target = var / "folders" / "tk" / "virtuoso-bridge-lite"
        self.links(var, target=target, owners={var: 0})
        for owner in (1000, 1001):
            with self.assertRaises(VbError):
                self.links(var, target=target, owners={var: owner})
        deep = self.root / "opt"
        with self.assertRaises(VbError) as cm:
            self.links(deep, target=deep / "tk" / "virtuoso-bridge-lite", owners={deep: 0})
        self.assertEqual(cm.exception.msg.params, {"path": str(deep)})
        below_home = self.home / "virtuoso-toolkit"
        with self.assertRaises(VbError):
            self.links(below_home, owners={below_home: 0})

    def test_windows_rule_is_unchanged(self):
        with self.assertRaises(VbError):
            self.links(self.root / "site", nt=True)
        with self.assertRaises(VbError):
            self.links(self.root / "site", nt=True, owners={self.root / "site": 0})   # Windows reports no owner

    def shared(self, nt=False, gid=1000, user="alice", getgrgid=lookup_group, **kw):
        from vbsetup.core.fsutil import reject_shared_tree
        _, stat_ = fake_stats(**kw)
        reject_shared_tree(self.home / "virtuoso-toolkit", nt=nt, stat=stat_, uid=1000, gid=gid, user=user,
                           getgrgid=getgrgid)

    def assert_refused(self, path, **kw):
        with self.assertRaises(VbError) as cm:
            self.shared(**kw)
        self.assertEqual(cm.exception.msg.code, "fs.shared_refused")
        self.assertEqual(cm.exception.msg.params, {"path": str(path)})

    def test_group_write_by_the_users_private_group_is_allowed(self):
        """Ubuntu's umask 0002 makes the user's own folders group-writable by a group only the user is in."""
        tk = self.home / "virtuoso-toolkit"
        self.shared(modes={tk: 0o775}, gids={tk: 1000})
        self.shared(modes={tk: 0o770, self.home: 0o2775}, gids={tk: 1000, self.home: 1000})
        self.shared(modes={tk: 0o775}, gids={tk: 1002}, gid=1002)   # the user listed as the only member
        self.shared(modes={tk: 0o775}, gids={tk: 1000}, owners={tk: 0})

    def test_group_write_by_a_shared_group_is_refused(self):
        tk = self.home / "virtuoso-toolkit"
        for gid in (100, 1001, 1003):    # other members, another name, the user's name with another member
            self.assert_refused(tk, modes={tk: 0o775}, gids={tk: gid})
        self.assert_refused(tk, modes={tk: 0o775}, gids={tk: 1002}, gid=1000)      # not the primary group
        self.assert_refused(tk, modes={tk: 0o775}, gids={tk: 1000}, user="bob")    # named after someone else

    def test_private_group_does_not_excuse_world_write_or_a_foreign_owner(self):
        tk = self.home / "virtuoso-toolkit"
        for mode in (0o777, 0o757, 0o767):
            self.assert_refused(tk, modes={tk: mode}, gids={tk: 1000})
        self.assert_refused(tk, modes={tk: 0o775}, gids={tk: 1000}, owners={tk: 2000})

    def test_failed_lookup_refuses_group_write(self):
        tk = self.home / "virtuoso-toolkit"
        self.assert_refused(tk, modes={tk: 0o775}, gids={tk: 4242})                 # no such group

        def no_user(uid):
            raise KeyError(uid)
        from vbsetup.core.fsutil import reject_shared_tree
        _, stat_ = fake_stats(modes={tk: 0o775}, gids={tk: 1000})
        with self.assertRaises(VbError):
            reject_shared_tree(tk, nt=False, stat=stat_, uid=1000, getpwuid=no_user, getgrgid=lookup_group)
        # a folder without group write needs no lookup at all
        reject_shared_tree(tk, nt=False, stat=fake_stats(gids={tk: 1000})[1], uid=1000, getpwuid=no_user,
                           getgrgid=no_user)

    def test_group_writable_ancestor_without_sticky_is_refused(self):
        for mode in (0o775, 0o757, 0o777):
            with self.assertRaises(VbError) as cm:
                self.shared(modes={self.root / "site": mode})
            self.assertEqual(cm.exception.msg.code, "fs.shared_refused")
            self.assertEqual(cm.exception.msg.params, {"path": str(self.root / "site")})
        with self.assertRaises(VbError):
            self.shared(modes={self.home / "virtuoso-toolkit": 0o775})

    def test_world_writable_ancestor_with_sticky_is_allowed(self):
        self.shared(modes={self.root / "site": 0o1777}, owners={self.root / "site": 0})
        self.shared(owners={self.root: 0, self.root / "site": 0})

    def test_foreign_owner_is_refused(self):
        with self.assertRaises(VbError) as cm:
            self.shared(owners={self.root / "site" / "home": 2000})
        self.assertEqual(cm.exception.msg.params, {"path": str(self.root / "site" / "home")})

    def test_shared_rule_is_posix_only(self):
        self.shared(nt=True, modes={self.root / "site": 0o777}, owners={self.root: 2000})

    def test_missing_entries_are_skipped(self):
        from vbsetup.core.fsutil import reject_shared_tree
        _, stat_ = fake_stats()

        def partial(p):
            if Path(p) == self.home / "virtuoso-toolkit":
                raise FileNotFoundError(str(p))
            return stat_(p)
        reject_shared_tree(self.home / "virtuoso-toolkit", nt=False, stat=partial, uid=1000)

    def test_make_dirs_never_adds_group_write(self):
        from unittest import mock
        from vbsetup.core import fsutil
        made = []
        real = os.mkdir

        def spy(path, mode=0o777, *a, **kw):
            made.append((Path(path), mode))
            return real(path, mode, *a, **kw)
        target = self.root / "a" / "b"
        with mock.patch.object(fsutil.os, "mkdir", side_effect=spy):
            fsutil.make_dirs(target)
            fsutil.make_dirs(target)
        self.assertEqual(made, [(self.root / "a", 0o755), (target, 0o755)])
        self.assertTrue(target.is_dir())

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_umask_002_toolkit_passes_its_own_check_again(self):
        from vbsetup.core.fsutil import make_dirs, reject_shared_tree
        old = os.umask(0o002)
        try:
            tk = self.root / "own" / "virtuoso-toolkit"
            make_dirs(tk)
            self.assertEqual(tk.stat().st_mode & 0o777, 0o755)
            os.chmod(self.root, 0o700)
            reject_shared_tree(tk)
        finally:
            os.umask(old)


class TestPaths(unittest.TestCase):
    def test_venv_paths_per_os(self):
        self.assertEqual(venv_python(Path("b"), nt=False), Path("b/.venv/bin/python"))
        self.assertEqual(venv_python(Path("b"), nt=True), Path("b/.venv/Scripts/python.exe"))
        self.assertEqual(bridge_exe(Path("b"), nt=True), Path("b/.venv/Scripts/virtuoso-bridge.exe"))
        self.assertEqual(bridge_exe(Path("b"), nt=False), Path("b/.venv/bin/virtuoso-bridge"))

    def test_locations_follow_home(self):
        with temp_home() as home:
            self.assertEqual(paths.home(), Path(home))
            self.assertEqual(paths.env_file(), Path(home, ".virtuoso-bridge", ".env"))
            self.assertEqual(paths.toolkit_record().name, "toolkit_dir.txt")
            self.assertEqual(paths.settings_file().name, "vbsetup.json")
            self.assertEqual(paths.log_file().name, "vbsetup.log")
            self.assertEqual(paths.ssh_dir(), Path(home, ".ssh"))


class TestRunner(unittest.TestCase):
    def test_merge_env_windows_is_case_insensitive(self):
        base = {"VB_REMOTE_HOST_V2": "x", "Path": "p"}
        self.assertEqual(_merge_env(base, {"VB_REMOTE_HOST_v2": None, "PATH": "q"}, True), {"PATH": "q"})

    def test_merge_env_posix_is_exact_case(self):
        base = {"VB_REMOTE_HOST_V2": "x"}
        self.assertEqual(_merge_env(base, {"VB_REMOTE_HOST_v2": None}, False), {"VB_REMOTE_HOST_V2": "x"})

    def test_missing_executable_raises_vberror(self):
        with self.assertRaises(VbError) as cm:
            Runner().run(["vb-no-such-tool-xyz", "-V"], timeout=5)
        self.assertEqual(cm.exception.msg.code, "run.not_found")
        self.assertEqual(cm.exception.msg.params, {"cmd": "vb-no-such-tool-xyz"})
        self.assertIn("vb-no-such-tool-xyz", str(cm.exception))

    def test_runner_env_none_removes_key_and_timeout_raises(self):
        os.environ["VB_T_REMOVE"] = "gone"
        self.addCleanup(os.environ.pop, "VB_T_REMOVE", None)
        code = "import os;print(os.environ.get('VB_T_REMOVE'), os.environ.get('VB_T_ADD'))"
        r = Runner().run([sys.executable, "-c", code], timeout=30, env={"VB_T_REMOVE": None, "VB_T_ADD": "yes"})
        self.assertEqual((r.code, r.out, r.err), (0, "None yes", ""))
        with self.assertRaises(VbError) as cm:
            Runner().run([sys.executable, "-c", "import time;time.sleep(30)"], timeout=1)
        self.assertEqual(cm.exception.msg.code, "run.timeout")
        self.assertEqual(cm.exception.msg.params["seconds"], 1)
        self.assertIn("check before retrying", str(cm.exception))

    def test_runner_stdin_and_utf8(self):
        code = "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read().upper() + b'\\n')"
        r = Runner().run([sys.executable, "-c", code], timeout=30, input_text="héllo")
        self.assertEqual(r.out, "HéLLO")
        r = Runner().run([sys.executable, "-c", "import sys;print(len(sys.stdin.read()))"], timeout=30)
        self.assertEqual(r.out, "0")                      # no input_text: stdin is empty, not inherited
        r = Runner().run([sys.executable, "-c", "import sys;sys.exit(3)"], timeout=30)
        self.assertEqual(r.code, 3)

    def test_fake_runner_matches_in_order_and_records(self):
        fake = FakeRunner([(lambda a: a[0] == "ssh", Result(0, "ok", "")),
                           (lambda a: True, lambda a: Result(1, "", "x"))])
        self.assertEqual(fake.run(["ssh", "h"], timeout=1, input_text="i").out, "ok")
        self.assertEqual(fake.run(["other"], timeout=1, env={"A": None}, new_session=True).code, 1)
        self.assertEqual(fake.calls[0], (["ssh", "h"], None, "i", False))
        self.assertEqual(fake.calls[1], (["other"], {"A": None}, None, True))
        with self.assertRaises(AssertionError):
            FakeRunner([]).run(["x"], timeout=1)


OLD_PY_SHIMS = (Path(INSTALLER, "__main__.py"), Path(INSTALLER, "vbsetup", "__main__.py"),
                Path(INSTALLER, "_pycheck.py"), Path(INSTALLER, "vbsetup", "__init__.py"))
APT_OS = 'NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n'
DNF_OS = 'NAME="Rocky Linux"\nID="rocky"\nID_LIKE="rhel centos fedora"\n'


class TestOldPython(unittest.TestCase):
    """The entry points must reach the 'get Python 3.9' hint on Python 3.6 instead of crashing."""

    def os_release(self, text):
        d = tempfile.mkdtemp(prefix="vbos ")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        p = Path(d, "os-release")
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_shims_are_python36_syntax(self):
        for path in OLD_PY_SHIMS:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 6))
            for node in ast.walk(tree):
                self.assertFalse(isinstance(node, ast.ImportFrom) and node.module == "__future__", path)
                self.assertNotIsInstance(node, ast.JoinedStr, path)
                self.assertNotIsInstance(node, ast.NamedExpr, path)

    def test_message_by_family_and_language(self):
        import _pycheck
        en, zh = load_catalog("en"), load_catalog("zh-TW")
        apt = "sudo apt install python3.9 python3.9-venv"
        text = _pycheck.message((3, 6, 9), {"LANG": "zh_TW.UTF-8"}, self.os_release(APT_OS))
        self.assertEqual(text, zh["prereq.python_old"].format(version="3.6") + "\n"
                         + zh["prereq.hint_python"].format(cmd=apt) + "\n")
        text = _pycheck.message((3, 6, 8), {"LC_ALL": "en_US.UTF-8", "LANG": "zh_TW.UTF-8"},
                                self.os_release(DNF_OS))
        self.assertEqual(text, en["prereq.python_old"].format(version="3.6") + "\n"
                         + en["prereq.hint_python"].format(cmd="sudo dnf install python39") + "\n")
        text = _pycheck.message((3, 8, 1), {}, self.os_release('ID="opensuse-leap"\nID_LIKE="suse opensuse"\n'))
        self.assertIn("sudo zypper install python39", text)
        text = _pycheck.message((3, 6, 0), {"LANG": "C"}, self.os_release("ID=arch\n"))
        self.assertEqual(text.splitlines()[1], en["prereq.hint_generic"])
        self.assertIn("python3.9 installer", en["prereq.hint_python"])
        self.assertIn("python3.9 installer", zh["prereq.hint_python"])

    def test_too_old_writes_and_returns_1(self):
        import io as _io
        import _pycheck
        out = _io.StringIO()
        self.assertEqual(_pycheck.too_old((3, 6, 9), {"VBSETUP_LANG": "en"}, out, self.os_release(DNF_OS)), 1)
        self.assertIn("sudo dnf install python39", out.getvalue())
        self.assertEqual(dict(_pycheck.PYTHON_CMDS), prereq_python_hints())   # the two tables must not drift

    def run_shim(self, code, cwd, lang):
        env = {k: v for k, v in os.environ.items() if k not in ("VBSETUP_LANG", "LC_ALL", "LANG", "PYTHONPATH")}
        env.update(PYTHONUTF8="1", LANG=lang)
        prelude = "import sys, runpy; sys.version_info = (3, 6, 15, 'final', 0); sys.argv = ['x', '--help']; "
        return subprocess.run([sys.executable, "-c", prelude + code], capture_output=True, text=True,
                              encoding="utf-8", env=env, cwd=cwd)

    def test_both_entry_points_stop_on_python_36(self):
        import _pycheck
        repo = os.path.dirname(INSTALLER)
        runs = (("runpy.run_path('installer', run_name='__main__')", repo),
                ("runpy.run_module('vbsetup', run_name='__main__', alter_sys=True)", INSTALLER))
        for code, cwd in runs:
            for lang, catalog in (("zh_TW.UTF-8", "zh-TW"), ("en_US.UTF-8", "en")):
                r = self.run_shim(code, cwd, lang)
                self.assertEqual(r.returncode, 1, (code, r.stdout, r.stderr))
                self.assertIn(load_catalog(catalog)["prereq.python_old"].format(version="3.6"), r.stderr)
                self.assertEqual(r.stderr, _pycheck.message((3, 6), {"LANG": lang}), code)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(r.stdout, "")


def prereq_python_hints():
    from vbsetup.core import prereq
    return dict(prereq._PYTHON_HINTS)


class TestEntryPoints(unittest.TestCase):
    def run_py(self, args, cwd):
        env = {**os.environ, "PYTHONUTF8": "1", "VBSETUP_LANG": "en"}
        env.pop("PYTHONPATH", None)
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8",
                              env=env, cwd=cwd)

    def test_entry_point_help_lists_commands(self):
        repo = os.path.dirname(INSTALLER)
        r = self.run_py(["installer", "--help"], repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        for name in ("connect", "install-bridge", "doctor", "lang"):
            self.assertIn(name, r.stdout)

    def test_module_entry_point_and_usage_error(self):
        r = self.run_py(["-m", "vbsetup", "--help"], INSTALLER)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("connect", r.stdout)
        r = self.run_py(["-m", "vbsetup", "connect"], INSTALLER)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--host", r.stdout)


if __name__ == "__main__":
    unittest.main()
