"""vbsetup prerequisites, run log and kit delegation."""
import os
import sys
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, temp_home

from vbsetup.core import kit, logbook, paths, prereq
from vbsetup.core.messages import VbError
from vbsetup.core.runner import Result

OK = Result(0, "", "")
FAIL = Result(1, "", "ModuleNotFoundError")
VI = namedtuple("VI", "major minor micro releaselevel serial")

UBUNTU = {"ID": "ubuntu", "ID_LIKE": "debian"}
APT_CMD = "sudo apt install openssh-client python3-venv python3-tk"
DNF_CMD = "sudo dnf install openssh-clients python3-tkinter"
ZYP_CMD = "sudo zypper install openssh python3-tk"
EL = {"ID": "rocky", "ID_LIKE": "rhel centos fedora"}


def which_all(name):
    return "/usr/bin/" + name


def codes(msgs):
    return [m.code for m in msgs]


def runner_ok():
    return FakeRunner([(lambda a: True, OK)])


def run_check(runner, which=which_all, **kw):
    with mock.patch.object(prereq.shutil, "which", side_effect=which):
        return prereq.check(runner, **kw)


class FamilyTests(unittest.TestCase):
    def test_family_detection(self):
        self.assertEqual(prereq.family({"ID": "ubuntu", "ID_LIKE": "debian"}), "apt")
        self.assertEqual(prereq.family({"ID": "rocky", "ID_LIKE": "rhel centos fedora"}), "dnf")
        self.assertEqual(prereq.family({"ID": "opensuse-leap", "ID_LIKE": "suse opensuse"}), "zypper")
        self.assertEqual(prereq.family({"ID": "almalinux"}), "dnf")
        self.assertEqual(prereq.family({"ID": "arch"}), "")
        self.assertEqual(prereq.family({}), "")

    def test_family_is_case_insensitive_and_apt_wins(self):
        self.assertEqual(prereq.family({"ID": "Ubuntu"}), "apt")
        self.assertEqual(prereq.family({"ID": "x", "ID_LIKE": "Fedora debian"}), "apt")

    def test_os_release_parsing(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "os-release"
            p.write_text('# c\n\nNAME="Rocky Linux"\nID=\'rocky\'\nID_LIKE="rhel centos fedora"\nX=a=b\n',
                         encoding="utf-8")
            r = prereq.os_release(p)
            self.assertEqual(r["NAME"], "Rocky Linux")
            self.assertEqual(r["ID"], "rocky")
            self.assertEqual(r["ID_LIKE"], "rhel centos fedora")
            self.assertEqual(r["X"], "a=b")
            self.assertEqual(len(r), 4)
            self.assertEqual(prereq.os_release(Path(d) / "nope"), {})
            self.assertEqual(prereq.os_release(Path(d)), {})


class CheckTests(unittest.TestCase):
    def test_all_present_is_ok_and_silent(self):
        ok, msgs = run_check(runner_ok(), nt=False, osrel=UBUNTU)
        self.assertTrue(ok)
        self.assertEqual(msgs, [])

    def test_check_reports_missing_ssh(self):
        def which(name):
            return None if name == "ssh" else "/usr/bin/" + name
        ok, msgs = run_check(runner_ok(), which=which, nt=False, osrel=UBUNTU)
        self.assertFalse(ok)
        self.assertEqual(codes(msgs), ["prereq.missing", "prereq.hint"])
        self.assertEqual(msgs[0].level, "error")
        self.assertEqual(msgs[0].params, {"item": "ssh"})
        self.assertEqual(msgs[1].level, "info")

    def test_missing_ssh_and_ssh_keygen(self):
        ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False, osrel=UBUNTU)
        self.assertEqual([m.params for m in msgs if m.code == "prereq.missing"],
                         [{"item": "ssh"}, {"item": "ssh-keygen"}])

    def test_python_too_old(self):
        with mock.patch.object(prereq.sys, "version_info", VI(3, 8, 10, "final", 0)):
            ok, msgs = run_check(runner_ok(), nt=False, osrel=UBUNTU)
        self.assertFalse(ok)
        self.assertEqual(msgs, [prereq.Msg("prereq.python_old", "error", {"version": "3.8"}),
                                prereq.Msg("prereq.hint_python", "info",
                                           {"cmd": "sudo apt install python3.9 python3.9-venv"})])

    def test_python_too_old_on_dnf_gets_the_python_hint(self):
        with mock.patch.object(prereq.sys, "version_info", VI(3, 6, 8, "final", 0)):
            ok, msgs = run_check(runner_ok(), nt=False, osrel={"ID": "rocky", "ID_LIKE": "rhel fedora"})
        self.assertEqual(codes(msgs), ["prereq.python_old", "prereq.hint_python"])
        self.assertEqual(msgs[-1].params, {"cmd": "sudo dnf install python39"})

    def test_python_too_old_and_more_missing_gets_both_hints(self):
        with mock.patch.object(prereq.sys, "version_info", VI(3, 8, 10, "final", 0)):
            ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False, osrel=UBUNTU)
        self.assertEqual(codes(msgs), ["prereq.python_old", "prereq.missing", "prereq.missing",
                                       "prereq.hint", "prereq.hint_python"])
        self.assertEqual(msgs[-2].params, {"cmd": APT_CMD})
        # an unknown family has one general hint, not the same one twice
        with mock.patch.object(prereq.sys, "version_info", VI(3, 8, 10, "final", 0)):
            ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False, osrel={"ID": "arch"})
        self.assertEqual(codes(msgs).count("prereq.hint_generic"), 1)

    def test_venv_probe_failure_and_runner_error_mean_missing(self):
        probe = [sys.executable, "-c", "import venv, ensurepip"]
        r = FakeRunner([(lambda a: a == probe, FAIL), (lambda a: True, OK)])
        ok, msgs = run_check(r, nt=False, osrel=UBUNTU)
        self.assertFalse(ok)
        self.assertEqual(msgs[0].params, {"item": "venv"})
        self.assertEqual(r.calls[0][0], probe)

        def boom(argv):
            raise VbError("run.not_found", {"cmd": "python"})
        r2 = FakeRunner([(lambda a: True, boom)])
        ok, msgs = run_check(r2, nt=False, osrel=UBUNTU)
        self.assertEqual(msgs[0].params, {"item": "venv"})

    def test_tkinter_only_when_gui_needed(self):
        tk = [sys.executable, "-c", "import tkinter"]
        r = FakeRunner([(lambda a: a == tk, FAIL), (lambda a: True, OK)])
        ok, msgs = run_check(r, nt=False, osrel=UBUNTU)
        self.assertTrue(ok)
        self.assertNotIn(tk, [c[0] for c in r.calls])
        ok, msgs = run_check(r, need_gui=True, nt=False, osrel=UBUNTU)
        self.assertFalse(ok)
        self.assertEqual(msgs[0].params, {"item": "tkinter"})

    def test_hint_per_family_once(self):
        for osrel, cmd in ((UBUNTU, APT_CMD),
                           ({"ID": "rocky", "ID_LIKE": "rhel fedora"}, DNF_CMD),
                           ({"ID": "opensuse-leap", "ID_LIKE": "suse"}, ZYP_CMD)):
            ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False, osrel=osrel)
            hints = [m for m in msgs if m.code == "prereq.hint"]
            self.assertEqual(len(hints), 1)
            self.assertEqual(hints[0].params, {"cmd": cmd})
            self.assertIs(msgs[-1], hints[0])

    def test_dnf_hint_names_the_tk_package_of_the_running_python(self):
        """RHEL-family 8/9/10 ship Python 3.6/3.9/3.12 as python3; another Python has its own Tk package."""
        def el(version_id, **more):
            return dict(EL, VERSION_ID=version_id, **more)
        cases = (
            (el("8.9"), (3, 9), "python39-tkinter"),
            (el("8.9"), (3, 8), "python38-tkinter"),
            (el("8"), (3, 11), "python3.11-tkinter"),
            (el("8.10"), (3, 12), "python3.12-tkinter"),
            (el("8.9"), (3, 6), "python3-tkinter"),                    # the platform Python itself
            (el("9.4"), (3, 9), "python3-tkinter"),
            (el("9.4"), (3, 11), "python3.11-tkinter"),
            (el("9"), (3, 12), "python3.12-tkinter"),
            (el("10.0"), (3, 12), "python3-tkinter"),
            (el("10.0"), (3, 13), "python3.13-tkinter"),
            ({"ID": "almalinux", "ID_LIKE": "rhel centos fedora", "VERSION_ID": "8.10"}, (3, 9), "python39-tkinter"),
            ({"ID": "rhel", "ID_LIKE": "fedora", "VERSION_ID": "8.10"}, (3, 9), "python39-tkinter"),
            ({"ID": "centos", "ID_LIKE": "rhel fedora", "VERSION_ID": "9"}, (3, 9), "python3-tkinter"),
            ({"ID": "fedora", "VERSION_ID": "40"}, (3, 12), "python3-tkinter"),
            ({"ID": "fedora", "VERSION_ID": "40"}, (3, 9), "python3-tkinter"),     # Fedora keeps python3-tkinter
            (el("7.9"), (3, 9), "python3-tkinter"),                    # an unknown release keeps it too
            (EL, (3, 9), "python3-tkinter"),                           # no VERSION_ID
            (el("eight"), (3, 9), "python3-tkinter"),
        )
        for osrel, version, package in cases:
            with self.subTest(osrel=osrel, version=version):
                self.assertEqual(prereq.tk_package(osrel, version), package)
                with mock.patch.object(prereq.sys, "version_info", VI(version[0], version[1], 0, "final", 0)):
                    ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False, osrel=osrel)
                hint = [m for m in msgs if m.code == "prereq.hint"]
                self.assertEqual([m.params for m in hint], [{"cmd": "sudo dnf install openssh-clients " + package}])

    def test_dnf_hint_never_names_python39(self):
        for version_id in ("8.9", "9.4", "10.0"):
            with mock.patch.object(prereq.sys, "version_info", VI(3, 9, 18, "final", 0)):
                ok, msgs = run_check(runner_ok(), which=lambda n: None, need_gui=True, nt=False,
                                     osrel=dict(EL, VERSION_ID=version_id))
            cmd = [m for m in msgs if m.code == "prereq.hint"][0].params["cmd"]
            self.assertNotIn("python39 ", cmd + " ")
            self.assertTrue(cmd.startswith("sudo dnf install openssh-clients "), cmd)

    def test_hint_windows_and_generic(self):
        ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=True)
        self.assertEqual(msgs[-1], prereq.Msg("prereq.hint_windows", "info"))
        ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False, osrel={"ID": "arch"})
        self.assertEqual(msgs[-1], prereq.Msg("prereq.hint_generic", "info"))

    def test_osrel_none_reads_file(self):
        with mock.patch.object(prereq, "os_release", return_value=UBUNTU) as m:
            ok, msgs = run_check(runner_ok(), which=lambda n: None, nt=False)
        m.assert_called_once()
        self.assertEqual(msgs[-1].params, {"cmd": APT_CMD})

    def test_nt_none_uses_os_name(self):
        with mock.patch.object(prereq.os, "name", "nt"):
            ok, msgs = run_check(runner_ok(), which=lambda n: None)
        self.assertEqual(msgs[-1].code, "prereq.hint_windows")

    def test_hint_lists_only_commands_never_runs(self):
        r = FakeRunner([(lambda a: True, FAIL)])
        run_check(r, which=lambda n: None, need_gui=True, nt=False, osrel=UBUNTU)
        flat = " ".join(" ".join(c[0]) for c in r.calls)
        for word in ("sudo", "apt", "dnf", "zypper"):
            self.assertNotIn(word, flat)


class LogbookTests(unittest.TestCase):
    def test_log_rotation_and_format(self):
        with temp_home():
            logbook.append("first\nsecond", "info")
            text = paths.log_file().read_text(encoding="utf-8")
            self.assertRegex(text, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ INFO first second\n$")
            logbook.append("h\u00e9llo", "error")
            lines = paths.log_file().read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[1].endswith(" ERROR h\u00e9llo"))

            log = paths.log_file()
            log.write_bytes(b"x" * 1000001)
            Path(str(log) + ".1").write_text("old", encoding="utf-8")
            logbook.append("after", "warn")
            self.assertEqual(os.path.getsize(str(log) + ".1"), 1000001)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)

            log.write_bytes(b"x" * 1000000)
            logbook.append("exact", "info")
            self.assertGreater(os.path.getsize(str(log)), 1000000)
            self.assertFalse(os.path.exists(str(log) + ".2"))

    def test_log_swallows_errors(self):
        with temp_home():
            os.makedirs(str(paths.log_file()))  # a directory where the file should be
            logbook.append("x", "info")


class KitTests(unittest.TestCase):
    def test_kit_root_and_module_load(self):
        root = kit.kit_root()
        self.assertTrue((root / "skills").is_dir())
        self.assertTrue((root / "tools" / "install_skills.py").is_file())
        self.assertEqual(kit.vnc_script(), root / "skills" / "vnc-connect" / "setup_vnc.py")
        self.assertTrue(kit.vnc_script().is_file())
        mod = kit.install_skills_module()
        self.assertEqual(mod.__name__, "_vb_install_skills")
        self.assertTrue(callable(getattr(mod, "main", None)))

    def test_missing_kit_root_raises(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(kit, "_candidate", return_value=Path(d)):
                with self.assertRaises(VbError) as cm:
                    kit.kit_root()
                self.assertEqual(cm.exception.msg.code, "kit.not_found")
                with self.assertRaises(VbError):
                    kit.install_skills_module()


if __name__ == "__main__":
    unittest.main()
