"""vbsetup bridge: pinned client install, venv, pip and per-profile CLI."""
import http.client
import os
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock
from pathlib import Path

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, temp_home

from vbsetup.core import bridge as B
from vbsetup.core import paths
from vbsetup.core.messages import VbError
from vbsetup.core.runner import Result

OK = Result(0, "", "")

GOOD = {"virtuoso-bridge-lite-abc/pyproject.toml": "[project]\n",
        "virtuoso-bridge-lite-abc/src/virtuoso_bridge/__init__.py": "x = 1\n"}


def make_zip(entries, path):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return Path(path)


class Base(unittest.TestCase):
    def setUp(self):
        old_umask = os.umask(0o022)      # folders the tests make are never group-writable, whatever the umask
        self.addCleanup(os.umask, old_umask)
        self.tmp = tempfile.mkdtemp(prefix="vbbr ")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.toolkit = Path(self.tmp) / "tk"

    def zip(self, entries, name="c.zip"):
        return make_zip(entries, Path(self.tmp) / name)

    def leftovers(self):
        if not self.toolkit.exists():
            return []
        return [p.name for p in self.toolkit.iterdir() if p.name.startswith(".vb-client-")]


class TestInstall(Base):
    def test_hash_mismatch_leaves_old_client(self):
        old = B.bridge_dir(self.toolkit)
        old.mkdir(parents=True)
        (old / "keep.txt").write_text("old", encoding="utf-8")
        z = self.zip(GOOD)
        with self.assertRaises(VbError) as cm:
            B.install_source(self.toolkit, local_zip=z, expected_sha256="0" * 64)
        self.assertEqual(cm.exception.msg.code, "bridge.hash_mismatch")
        self.assertEqual((old / "keep.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual(self.leftovers(), [])
        self.assertEqual([p.name for p in self.toolkit.iterdir()], ["virtuoso-bridge-lite"])

    def test_zip_slip_rejected(self):
        old = B.bridge_dir(self.toolkit)
        old.mkdir(parents=True)
        (old / "keep.txt").write_text("old", encoding="utf-8")
        for bad in ("../evil", "/abs", "a\\..\\evil", "C:/x"):
            z = self.zip({bad: "x", "pyproject.toml": ""}, "s.zip")
            with self.assertRaises(VbError) as cm:
                B.install_source(self.toolkit, local_zip=z, expected_sha256=B.sha256_file(z))
            self.assertEqual(cm.exception.msg.code, "bridge.zip_unsafe", bad)
            self.assertEqual((old / "keep.txt").read_text(encoding="utf-8"), "old")
            self.assertEqual(self.leftovers(), [])
        self.assertFalse((self.toolkit / "evil").exists())
        self.assertFalse((Path(self.tmp) / "evil").exists())

    def test_symlink_entry_rejected(self):
        z = Path(self.tmp) / "l.zip"
        with zipfile.ZipFile(z, "w") as zf:
            info = zipfile.ZipInfo("lnk")
            info.external_attr = 0o120777 << 16
            zf.writestr(info, "/etc")
        with self.assertRaises(VbError) as cm:
            B.install_source(self.toolkit, local_zip=z, expected_sha256=B.sha256_file(z))
        self.assertEqual(cm.exception.msg.code, "bridge.zip_unsafe")

    def test_install_from_local_zip_with_single_top_folder(self):
        z = self.zip(GOOD)
        backup = B.install_source(self.toolkit, local_zip=z, expected_sha256=B.sha256_file(z).lower())
        self.assertIsNone(backup)
        dest = B.bridge_dir(self.toolkit)
        self.assertTrue((dest / "pyproject.toml").is_file())
        self.assertTrue((dest / "src" / "virtuoso_bridge" / "__init__.py").is_file())
        self.assertEqual(self.leftovers(), [])

    def test_not_a_bridge_zip(self):
        z = self.zip({"pyproject.toml": ""})
        with self.assertRaises(VbError) as cm:
            B.install_source(self.toolkit, local_zip=z, expected_sha256=B.sha256_file(z))
        self.assertEqual(cm.exception.msg.code, "bridge.zip_not_bridge")
        self.assertEqual(self.leftovers(), [])

    def test_download_failure_is_a_vberror(self):
        def boom(url, dest):
            raise OSError("no route")
        with self.assertRaises(VbError) as cm:
            B.install_source(self.toolkit, fetch=boom)
        self.assertEqual(cm.exception.msg.code, "bridge.download_failed")
        self.assertEqual(self.leftovers(), [])

    def test_http_exception_is_a_vberror(self):
        old = B.bridge_dir(self.toolkit)
        old.mkdir(parents=True)
        (old / "keep.txt").write_text("old", encoding="utf-8")

        def boom(url, dest):
            raise http.client.IncompleteRead(b"")
        with self.assertRaises(VbError) as cm:
            B.install_source(self.toolkit, fetch=boom)
        self.assertEqual(cm.exception.msg.code, "bridge.download_failed")
        self.assertEqual((old / "keep.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual(self.leftovers(), [])

    def test_swap_failure_restores_old_client(self):
        old = B.bridge_dir(self.toolkit)
        old.mkdir(parents=True)
        (old / "keep.txt").write_text("old", encoding="utf-8")
        z = self.zip(GOOD)
        real = B.os.replace

        def flaky(src, dst):
            if Path(dst) == old and ".bak-" not in str(src):
                raise OSError("locked")
            return real(src, dst)
        with mock.patch.object(B.os, "replace", flaky):
            with self.assertRaises(VbError) as cm:
                B.install_source(self.toolkit, local_zip=z, expected_sha256=B.sha256_file(z))
        self.assertEqual(cm.exception.msg.code, "bridge.replace_failed")
        self.assertEqual((old / "keep.txt").read_text(encoding="utf-8"), "old")
        self.assertEqual([p.name for p in self.toolkit.iterdir()], ["virtuoso-bridge-lite"])

    def test_fetch_used_when_no_local_zip(self):
        z = self.zip(GOOD)
        seen = []

        def fetch(url, dest):
            seen.append(url)
            Path(dest).write_bytes(z.read_bytes())
        B.install_source(self.toolkit, expected_sha256=B.sha256_file(z), fetch=fetch)
        self.assertEqual(seen, [B.BRIDGE_ZIP_URL])
        self.assertTrue((B.bridge_dir(self.toolkit) / "pyproject.toml").is_file())

    def test_old_client_backed_up_not_deleted(self):
        old = B.bridge_dir(self.toolkit)
        old.mkdir(parents=True)
        (old / "keep.txt").write_text("old", encoding="utf-8")
        z = self.zip(GOOD)
        backup = B.install_source(self.toolkit, local_zip=z, expected_sha256=B.sha256_file(z))
        self.assertIsNotNone(backup)
        self.assertEqual((backup / "keep.txt").read_text(encoding="utf-8"), "old")
        self.assertFalse((old / "keep.txt").exists())
        self.assertTrue((old / "pyproject.toml").is_file())


class TestVenv(Base):
    def setUp(self):
        super().setUp()
        self.bd = Path(self.tmp) / "bridge"
        self.bd.mkdir()

    def fake_venv(self, with_exe=False):
        py = paths.venv_python(self.bd, nt=False)
        py.parent.mkdir(parents=True)
        py.write_text("", encoding="utf-8")
        if with_exe:
            paths.bridge_exe(self.bd, nt=False).write_text("", encoding="utf-8")

    def test_venv_rebuild_moves_old_aside(self):
        self.fake_venv()
        py = str(paths.venv_python(self.bd, nt=False))
        r = FakeRunner([(lambda a: a == [py, "-m", "pip", "--version"], Result(1, "", "broken")),
                        (lambda a: a[1:3] == ["-m", "venv"], OK)])
        backup = B.ensure_venv(r, self.bd, python="pybase", nt=False)
        self.assertIsNotNone(backup)
        self.assertTrue(Path(backup).is_dir())
        self.assertFalse((self.bd / ".venv").exists())
        self.assertEqual(r.calls[-1][0], ["pybase", "-m", "venv", str(self.bd / ".venv")])

    def test_venv_whose_python_runs_but_pip_is_missing_is_rebuilt(self):
        self.fake_venv()
        py = str(paths.venv_python(self.bd, nt=False))
        r = FakeRunner([(lambda a: a == [py, "--version"], Result(0, "Python 3.12.3", "")),
                        (lambda a: a == [py, "-m", "pip", "--version"],
                         Result(1, "", "/b/.venv/bin/python: No module named pip")),
                        (lambda a: a[1:3] == ["-m", "venv"], OK)])
        backup = B.ensure_venv(r, self.bd, python="pybase", nt=False)
        self.assertIsNotNone(backup)
        self.assertEqual([c[0] for c in r.calls], [[py, "-m", "pip", "--version"],
                                                   ["pybase", "-m", "venv", str(self.bd / ".venv")]])

    def test_healthy_venv_untouched_and_failed_create_raises(self):
        self.fake_venv()
        py = str(paths.venv_python(self.bd, nt=False))
        r = FakeRunner([(lambda a: a == [py, "-m", "pip", "--version"], Result(0, "pip 24.0", ""))])
        self.assertIsNone(B.ensure_venv(r, self.bd, nt=False))
        self.assertEqual(len(r.calls), 1)
        bd2 = Path(self.tmp) / "b2"
        bd2.mkdir()
        r2 = FakeRunner([(lambda a: True, Result(1, "", "nope"))])
        with self.assertRaises(VbError) as cm:
            B.ensure_venv(r2, bd2, nt=False)
        self.assertEqual(cm.exception.msg.code, "bridge.venv_failed")

    def test_venv_failure_carries_the_advice(self):
        advice = "\n".join(["noise %d" % i for i in range(30)] +
                           ["The virtual environment was not created successfully because ensurepip is not",
                            "available.", "    apt install python3.12-venv"])
        for res in (Result(1, "", advice), Result(1, advice, "")):
            with self.assertRaises(VbError) as cm:
                B.ensure_venv(FakeRunner([(lambda a: True, res)]), self.bd, python="pybase", nt=False)
            detail = cm.exception.msg.params["detail"]
            self.assertIn("apt install python3.12-venv", detail)
            self.assertNotIn("noise 0\n", detail)
            self.assertIn("apt install python3.12-venv", str(cm.exception))
        for lang in ("en", "zh-TW"):
            from vbsetup.core.messages import load_catalog
            self.assertIn("{detail}", load_catalog(lang)["bridge.venv_failed"])

    def test_pip_only_when_needed(self):
        self.fake_venv(with_exe=True)
        py = str(paths.venv_python(self.bd, nt=False))
        r = FakeRunner([(lambda a: a == [py, "-c", "import virtuoso_bridge"], OK)])
        self.assertFalse(B.ensure_package(r, self.bd, nt=False))
        self.assertEqual(len(r.calls), 1)
        r = FakeRunner([(lambda a: a == [py, "-c", "import virtuoso_bridge"], Result(1, "", "ImportError")),
                        (lambda a: a[1:3] == ["-m", "pip"], OK)])
        self.assertTrue(B.ensure_package(r, self.bd, nt=False))
        pips = [c[0] for c in r.calls if c[0][1:3] == ["-m", "pip"]]
        self.assertEqual(pips, [[py, "-m", "pip", "install", "--upgrade", "pip"],
                                [py, "-m", "pip", "install", "-e", str(self.bd)]])

    def test_pip_failure_detail_is_tail_of_stderr(self):
        self.fake_venv()
        err = "\n".join("line%d" % i for i in range(40))
        r = FakeRunner([(lambda a: a[1:3] == ["-m", "pip"] and "--upgrade" in a, OK),
                        (lambda a: a[1:3] == ["-m", "pip"], Result(1, "", err)),
                        (lambda a: True, Result(1, "", ""))])
        with self.assertRaises(VbError) as cm:
            B.ensure_package(r, self.bd, nt=False)
        self.assertEqual(cm.exception.msg.code, "bridge.pip_failed")
        detail = cm.exception.msg.params["detail"]
        self.assertIn("line39", detail)
        self.assertNotIn("line0\n", detail)


class TestCli(unittest.TestCase):
    ENV = "/h/.env"

    def test_default_preflight_blocks_command(self):
        for res in (Result(2, "", "unknown command"), Result(0, "resolved profile : v2", "")):
            r = FakeRunner([(lambda a: a[1:3] == ["profile", "show"], res),
                            (lambda a: a[1] == "start", OK)])
            with self.assertRaises(VbError) as cm:
                B.run_for_profile(r, "vb", ["start"], None, self.ENV, 60)
            self.assertEqual(cm.exception.msg.code, "bridge.default_unconfirmed")
            self.assertFalse(any(c[0][1] == "start" for c in r.calls))

    def test_default_preflight_passes_then_runs(self):
        show = Result(0, "x\nresolved profile : (default)\r\ny", "")
        r = FakeRunner([(lambda a: a[1:3] == ["profile", "show"], show),
                        (lambda a: a[1] == "status", Result(0, "ok", ""))])
        res = B.run_for_profile(r, "vb", ["status"], "(default)", self.ENV, 60)
        self.assertEqual(res.out, "ok")
        self.assertEqual(r.calls[0][0], ["vb", "profile", "show", "--env", self.ENV])
        self.assertEqual(r.calls[1][0], ["vb", "status", "--env", self.ENV])
        self.assertEqual(r.calls[0][1], B.child_env(None))
        self.assertEqual(r.calls[1][1], B.child_env(None))

    def test_named_profile_argv_and_child_env(self):
        r = FakeRunner([(lambda a: True, OK)])
        B.run_for_profile(r, "vb", ["start"], "v2", self.ENV, 60)
        self.assertEqual(r.calls[0][0], ["vb", "start", "-p", "v2", "--env", self.ENV])
        env = r.calls[0][1]
        self.assertEqual(len(r.calls), 1)
        self.assertIn("VB_PROFILE", env)
        self.assertIn("VB_REMOTE_HOST_v2", env)
        self.assertIn("VB_CLIENT_ID_v2", env)
        self.assertTrue(all(v is None for v in env.values()))
        with self.assertRaises(VbError):
            B.bridge_argv("vb", ["start"], "bad name", self.ENV)
        self.assertEqual(B.bridge_argv("vb", ["start"], None, "e"), ["vb", "start", "--env", "e"])
        self.assertIn("VB_REMOTE_HOST", B.child_env(None))

    def test_parse_load_line_and_daemon_ok(self):
        self.assertEqual(B.parse_load_line('x\n  load("/a b/setup.il")\n'), 'load("/a b/setup.il")')
        self.assertIsNone(B.parse_load_line("nothing"))
        self.assertTrue(B.daemon_ok("a\n[daemon] OK\n"))
        self.assertFalse(B.daemon_ok("[daemon] FAIL"))


class TestToolkitAndInit(unittest.TestCase):
    def test_resolve_toolkit_order(self):
        with temp_home() as h:
            self.assertEqual(B.resolve_toolkit(None), Path(h) / "virtuoso-toolkit")
            self.assertEqual(B.resolve_toolkit("/x/y"), Path("/x/y"))
            rec = paths.toolkit_record()
            rec.parent.mkdir(parents=True)
            rec.write_text("\ufeff" + str(Path(h) / "rec") + "\n", encoding="utf-8")
            self.assertEqual(B.resolve_toolkit(None), Path(h) / "virtuoso-toolkit")
            client = Path(h) / "rec" / "virtuoso-bridge-lite"
            client.mkdir(parents=True)
            (client / "pyproject.toml").write_text("", encoding="utf-8")
            self.assertEqual(B.resolve_toolkit(None), Path(h) / "rec")
            self.assertEqual(B.resolve_toolkit("/x/y"), Path("/x/y"))

    def test_save_toolkit_record_needs_exe(self):
        with temp_home() as h:
            tk = Path(h) / "tk"
            B.save_toolkit_record(tk, Path(h) / "missing")
            self.assertFalse(paths.toolkit_record().exists())
            exe = Path(h) / "vb.exe"
            exe.write_text("", encoding="utf-8")
            B.save_toolkit_record(tk, exe)
            self.assertEqual(paths.toolkit_record().read_bytes(), str(tk).encode("utf-8"))

    def test_init_env_requires_env_file(self):
        with temp_home():
            r = FakeRunner([(lambda a: a == ["vb", "init", "alice@eda.example.com"], OK)])
            with self.assertRaises(VbError) as cm:
                B.init_env(r, "vb", "eda.example.com", "alice")
            self.assertEqual(cm.exception.msg.code, "bridge.init_failed")

            def make(argv):
                paths.env_file().parent.mkdir(parents=True, exist_ok=True)
                paths.env_file().write_text("", encoding="utf-8")
                return OK
            r = FakeRunner([(lambda a: a[1] == "init", make)])
            B.init_env(r, "vb", "eda.example.com", "alice")


if __name__ == "__main__":
    unittest.main()
