"""Credential and loopback rules; these tests start no network process."""

import importlib.util
from pathlib import Path
import sys
import unittest


def helper(name):
    path = Path(__file__).resolve().parents[2] / "skills" / "vnc-connect" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ConnectionHelperTests(unittest.TestCase):
    def test_ssh_uses_native_interactive_auth(self):
        ssh = helper("setup_ssh")
        args = ssh.ssh_args("ssh", "eda.example.com", "designer", 22, False, (9, 0))
        self.assertEqual(args, ["ssh", "-p", "22", "-o", "StrictHostKeyChecking=ask", "designer@eda.example.com"])
        with self.assertRaises(ValueError):
            ssh.ssh_args("ssh", "-option", "designer", 22, False, (9, 0))

    def test_legacy_keyword_tracks_client_version(self):
        ssh = helper("setup_ssh")
        for version, keyword in [((8, 4), "PubkeyAcceptedKeyTypes"), ((8, 5), "PubkeyAcceptedAlgorithms")]:
            with self.subTest(version=version):
                self.assertIn(keyword + "=+ssh-rsa", ssh.ssh_args("ssh", "eda.example.com", "designer", 22, True, version))

    def test_vnc_uses_loopback_and_password_free_url(self):
        vnc = helper("setup_vnc")
        command = vnc.proxy_command("eda.example.com", 5932, 6080, "fixture web")
        self.assertEqual(command[-2:], ["127.0.0.1:6080", "eda.example.com:5932"])
        self.assertNotIn("--", command)  # '--' triggers rebind.so crash on Windows websockify
        self.assertEqual(vnc.browser_address(6080), "http://127.0.0.1:6080/vnc.html")
        with self.assertRaises(ValueError):
            vnc.proxy_command("eda.example.com", 65536, 6080, "fixture web")
        with self.assertRaises(ValueError):
            vnc.proxy_command("-badhost", 5932, 6080, "fixture web")

    def test_vnc_target_display_mapping_and_zip_safety(self):
        import io
        import tempfile
        import zipfile

        vnc = helper("setup_vnc")
        self.assertEqual(vnc.parse_vnc_target("eda.example.com:12"), ("eda.example.com", 5912))
        self.assertEqual(vnc.parse_vnc_target("eda.example.com:0"), ("eda.example.com", 5900))
        self.assertEqual(vnc.parse_vnc_target("eda.example.com:5932"), ("eda.example.com", 5932))
        self.assertEqual(vnc.parse_vnc_target("[2001:db8::1]:7"), ("2001:db8::1", 5907))
        self.assertEqual(
            vnc.browser_address(6080, autoconnect=True),
            "http://127.0.0.1:6080/vnc.html?autoconnect=true&resize=scale",
        )
        with self.assertRaises(ValueError):
            vnc.parse_vnc_target("-inject:12")
        with self.assertRaises(ValueError):
            vnc.parse_vnc_target("eda.example.com:70000")

        # Verify Zip-Slip traversal protection in auto-installer
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../escape.txt", "bad")
        buf.seek(0)
        with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(buf, "r") as zf:
            with self.assertRaises(ValueError):
                vnc._safe_extract_zip(zf, Path(td))

    def run_ensure(self, vnc, websockify_reason, novnc_dir):
        """main(--ensure) with the two installers replaced: no network, no pip, no proxy process."""
        import contextlib
        import io

        started = []
        vnc.install_websockify = lambda: websockify_reason
        vnc._externally_managed = lambda: False                     # not the test machine's own Python
        vnc.resolve_or_install_novnc = lambda **kw: novnc_dir
        vnc.ensure_background_proxy = lambda *a: started.append(a) or 0
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = vnc.main(["--target", "eda.example.com:12", "--ensure"])
        return rc, out.getvalue(), started

    def test_vnc_installs_by_itself_and_lists_what_it_could_not_install(self):
        """The user does not install anything by hand: only a failed automatic installation is reported, as one list."""
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            Path(td, "vnc.html").write_text("x", encoding="utf-8")
            rc, out, started = self.run_ensure(helper("setup_vnc"), "", Path(td))
            self.assertEqual(rc, 0)
            self.assertEqual(len(started), 1)                      # everything present or installed: the proxy starts
            self.assertNotIn("VNC_SETUP_MISSING", out)

            rc, out, started = self.run_ensure(helper("setup_vnc"), "ERROR: Could not find a version that satisfies websockify", Path(td))
            self.assertEqual((rc, started), (2, []))
            self.assertIn("VNC_SETUP_MISSING 1 item(s)", out)
            self.assertIn("error: ERROR: Could not find a version", out)
            self.assertIn("--no-index --find-links wheels websockify", out)
            self.assertNotIn("noVNC 1.5.0 web files", out)

        vnc = helper("setup_vnc")
        vnc._novnc_error = "URLError: no route to host"
        rc, out, started = self.run_ensure(vnc, "pip timed out", None)
        self.assertEqual((rc, started), (2, []))
        self.assertIn("VNC_SETUP_MISSING 2 item(s)", out)          # both parts were tried: one complete list
        self.assertIn("error: URLError: no route to host", out)
        self.assertIn("vnc.html", out)
        self.assertIn("Do not run this command again until the user says it is fixed", out)

    def test_novnc_download_is_checked_against_the_release_contents(self):
        """The archive is unpacked only when its contents are the pinned release; a re-packed archive still passes."""
        import contextlib
        import io
        import tempfile
        import zipfile

        vnc = helper("setup_vnc")
        self.assertRegex(vnc.NOVNC_CONTENT_SHA256, r"^[0-9a-f]{64}$")

        def archive(files, method):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", method) as zf:
                for name, body in files:
                    zf.writestr(name, body)
            return buf.getvalue()

        files = [("noVNC-1.5.0/vnc.html", "<html>"), ("noVNC-1.5.0/core/rfb.js", "export default 1;")]
        good = archive(files, zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(io.BytesIO(good)) as a, zipfile.ZipFile(io.BytesIO(archive(files[::-1], zipfile.ZIP_STORED))) as b, \
                zipfile.ZipFile(io.BytesIO(archive([files[0], (files[1][0], "export default 2;")], zipfile.ZIP_DEFLATED))) as c:
            self.assertEqual(vnc.content_digest(a), vnc.content_digest(b))       # order and compression do not matter
            self.assertNotEqual(vnc.content_digest(a), vnc.content_digest(c))    # one changed byte does
            pinned = vnc.content_digest(a)

        vnc.candidate_novnc_dirs = lambda script_file=None: []
        vnc._download = lambda url, dest: Path(dest).write_bytes(good)           # no network in this test
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(vnc.resolve_or_install_novnc(install_root=Path(td)))              # not the pinned release
            self.assertIn("is not the noVNC 1.5.0 release", vnc._novnc_error)
            self.assertEqual([p.name for p in Path(td).iterdir()], [])                          # nothing unpacked, nothing left
            vnc.NOVNC_CONTENT_SHA256 = pinned
            found = vnc.resolve_or_install_novnc(install_root=Path(td))
            self.assertTrue((found / "vnc.html").is_file())

    def test_websockify_install_reports_the_reason(self):
        vnc = helper("setup_vnc")
        import contextlib
        import io

        calls = []
        vnc._has_websockify = lambda: False

        def fake(args, timeout):
            calls.append(args[2:4])
            return "No module named pip" if len(calls) == 1 else ""

        with contextlib.redirect_stdout(io.StringIO()):
            vnc._run_quiet = fake
            self.assertEqual(vnc.install_websockify(), "")
            self.assertEqual(calls, [["pip", "install"], ["ensurepip", "--upgrade"], ["pip", "install"]])   # pip added, then retried
            vnc._run_quiet = lambda args, timeout: "ProxyError | Could not find a version"
            self.assertIn("ProxyError", vnc.install_websockify())
        self.assertEqual(helper("setup_vnc")._run_quiet([sys.executable, "-c", "raise SystemExit(3)"], 30), "exit code 3")


# What a system Python that its package manager owns (PEP 668) prints. The key line comes first, and the
# last three lines, which are all that the short reason keeps, do not contain it.
ENSUREPIP_DISABLED = """ensurepip is disabled in Debian/Ubuntu for the system python.

Python modules for the system python are usually handled by dpkg and apt-get.

    apt install python3-<module name>

Install the python3-pip package to use pip itself.  Using pip together
with the system python might have unexpected results for any system installed
module, so use it on your own risk, or make sure to only use it in virtual
environments.
"""
ENSUREPIP_TAIL = ("with the system python might have unexpected results for any system installed | module, so use "
                  "it on your own risk, or make sure to only use it in virtual | environments.")
PIP_EXTERNALLY_MANAGED = """error: externally-managed-environment

× This environment is externally managed
╰─> To install Python packages system-wide, try apt install
    python3-xyz, where xyz is the package you are trying to
    install.

    See /usr/share/doc/python3.12/README.venv for more information.

note: If you believe this is a mistake, please contact your Python installation or OS distribution provider.
You can override this, at the risk of breaking your Python installation or OS, by passing
--break-system-packages.
hint: See PEP 668 for the detailed specification.
"""


class SystemManagedPythonTests(unittest.TestCase):
    """pip and ensurepip refuse a Python that the system's package manager owns: point to the system package."""

    def setUp(self):
        import tempfile

        self.vnc = helper("setup_vnc")
        self.tmp = Path(tempfile.mkdtemp(prefix="vnc pep668 "))
        self.addCleanup(__import__("shutil").rmtree, str(self.tmp), True)
        self.calls = []

    def os_release(self, text):
        path = self.tmp / "os-release"
        path.write_text(text, encoding="utf-8")
        self.vnc.OS_RELEASE = path

    def patch(self, target, name, value):
        from unittest import mock

        patcher = mock.patch.object(target, name, value)    # a shared module: put it back after the test
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_run(self, outputs):
        """subprocess.run that answers pip / ensurepip with the given (code, stdout, stderr) and records argv."""
        import subprocess

        def run(args, **kw):
            self.calls.append(list(args))
            key = "ensurepip" if "ensurepip" in args else "pip"
            code, out, err = outputs[key]
            return subprocess.CompletedProcess(args, code, out, err)
        self.patch(self.vnc.subprocess, "run", run)

    def report(self, reason):
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.vnc.report_missing(reason, True)
        self.assertEqual(rc, 2)
        return out.getvalue()

    def install(self):
        import contextlib
        import io

        self.vnc._has_websockify = lambda: False
        with contextlib.redirect_stdout(io.StringIO()):
            return self.vnc.install_websockify()

    def assert_system_hint(self, out, command):
        self.assertIn(command, out)
        self.assertNotIn("--find-links", out)
        self.assertNotIn("pip download", out)
        self.assertNotIn("--break-system-packages", out)          # pip's own override hint is not passed on

    def test_ensurepip_disabled_is_seen_beyond_the_short_tail(self):
        """The real ensurepip message: its key line is the first one, the kept tail does not have it."""
        self.vnc._externally_managed = lambda: False          # the text alone must be enough
        self.os_release('NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\nVERSION_ID="26.04"\n')
        for stream in ("stdout", "stderr"):
            with self.subTest(stream=stream):
                out, err = (ENSUREPIP_DISABLED, "") if stream == "stdout" else ("", ENSUREPIP_DISABLED)
                self.fake_run({"pip": (1, "", "/usr/bin/python3: No module named pip\n"),
                               "ensurepip": (1, out, err)})
                reason = self.install()
                self.assertEqual(reason, "ensurepip is disabled in Debian/Ubuntu for the system python.")
                self.assert_system_hint(self.report(reason), "sudo apt install python3-websockify")

    def test_pip_externally_managed_is_seen_beyond_the_short_tail(self):
        self.vnc._externally_managed = lambda: False
        self.os_release("ID=debian\nVERSION_ID=12\n")
        self.fake_run({"pip": (1, "", PIP_EXTERNALLY_MANAGED), "ensurepip": (0, "", "")})
        reason = self.install()
        self.assertEqual(reason, "error: externally-managed-environment")
        self.assert_system_hint(self.report(reason), "sudo apt install python3-websockify")

    def test_marker_file_alone_is_enough(self):
        """A reason without the key line (here the truncated ensurepip tail) and the stdlib marker file."""
        self.vnc._externally_managed = lambda: True
        self.os_release("ID=ubuntu\nID_LIKE=debian\n")
        self.assert_system_hint(self.report(ENSUREPIP_TAIL), "sudo apt install python3-websockify")

    def test_hint_per_family(self):
        self.vnc._externally_managed = lambda: True
        for text, expected in (('ID="rocky"\nID_LIKE="rhel centos fedora"\n', "sudo dnf install python3-websockify"),
                               ("ID=fedora\n", "sudo dnf install python3-websockify"),
                               ("ID=linuxmint\nID_LIKE='ubuntu debian'\n", "sudo apt install python3-websockify"),
                               ("ID=x\nID_LIKE=Fedora debian\n", "sudo apt install python3-websockify"),
                               ("ID=arch\n", "Install websockify with your system package manager")):
            with self.subTest(text=text):
                self.os_release(text)
                self.assert_system_hint(self.report("pip refused"), expected)
        self.vnc.OS_RELEASE = self.tmp / "missing"
        self.assert_system_hint(self.report("pip refused"), "Install websockify with your system package manager")
        self.assertEqual(self.vnc.os_family(self.tmp / "missing"), "")
        self.assertEqual(self.vnc.os_family(self.tmp), "")                   # a folder, not a file

    def test_other_failures_keep_the_pip_advice(self):
        self.vnc._externally_managed = lambda: False
        self.os_release("ID=ubuntu\n")
        out = self.report("ProxyError | Could not find a version that satisfies websockify")
        self.assertIn("--no-index --find-links wheels websockify", out)
        self.assertNotIn("python3-websockify", out)

    def test_never_sudo_never_break_system_packages(self):
        self.vnc._externally_managed = lambda: True
        self.fake_run({"pip": (1, "", PIP_EXTERNALLY_MANAGED), "ensurepip": (1, ENSUREPIP_DISABLED, "")})
        self.install()
        self.assertTrue(self.calls)
        for argv in self.calls:
            self.assertEqual(argv[0], sys.executable)
            self.assertNotIn("sudo", argv)
            self.assertNotIn("--break-system-packages", argv)

    def test_externally_managed_marker(self):
        """The PEP 668 marker in the stdlib folder counts only outside a virtual environment."""
        vnc = self.vnc
        stdlib = self.tmp / "stdlib"
        stdlib.mkdir()
        self.patch(vnc.sysconfig, "get_path", lambda name, *a, **k: str(stdlib))
        base = sys.base_prefix
        vnc.sys = type(sys)("sys_stand_in")
        vnc.sys.prefix = vnc.sys.base_prefix = base
        self.assertFalse(vnc._externally_managed())
        (stdlib / "EXTERNALLY-MANAGED").write_text("[externally-managed]\n", encoding="utf-8")
        self.assertTrue(vnc._externally_managed())
        vnc.sys.prefix = str(self.tmp / "venv")                        # a venv: pip may install there
        self.assertFalse(vnc._externally_managed())

        def broken(name, *a, **k):
            raise KeyError(name)
        vnc.sys.prefix = base
        self.patch(vnc.sysconfig, "get_path", broken)
        self.assertFalse(vnc._externally_managed())
