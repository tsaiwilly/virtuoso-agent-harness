"""vbsetup command line: commands, prompts, exit codes, and the password and preflight rules end to end."""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, temp_home

from vbsetup import cli
from vbsetup.core import bridge as B
from vbsetup.core import envfile, kit, paths, prereq
from vbsetup.core import sshsetup as S
from vbsetup.core.messages import load_catalog
from vbsetup.core.runner import Result

HOST, USER = "eda.example.com", "alice"
PW = "pw-Secr3t!"
KEYB64 = "dmItdGVzdC1ob3N0LWtleS1ieXRlcy0wMTIzNDU2Nzg5"   # base64 of b"vb-test-host-key-bytes-0123456789"
FINGERPRINT = "ssh-rsa SHA256:G8Q+AleGCZlAuBmwGsV4OBL+rnuhpKv/BaO7+fGR8wo"
KH_OUT = "# Host eda.example.com found: line 1\neda.example.com ssh-rsa " + KEYB64 + "\n"
PUB = "ssh-rsa AAAAB3Nza-test alice@eda.example.com"
OK = Result(0, "", "")
PROBE = (lambda a: a[:2] == [sys.executable, "-c"], OK)     # prereq import probes
SHOW_DEFAULT = Result(0, "resolved profile : (default)", "")
GOOD_ZIP = {"virtuoso-bridge-lite-abc/pyproject.toml": "[project]\n",
            "virtuoso-bridge-lite-abc/src/virtuoso_bridge/__init__.py": "x = 1\n"}
CONNECT = ["connect", "--host", HOST, "--user", USER]
BASE_ENV = "# mine\nVB_REMOTE_HOST=eda.example.com\n"
V2_BLOCK = ("\n# profile: v2\nVB_REMOTE_HOST_v2=eda.example.com\nVB_REMOTE_USER_v2=alice\n"
            "VB_REMOTE_PORT_v2=65076\nVB_LOCAL_PORT_v2=65077\n")


def en(code, **params):
    return load_catalog("en")[code].format(**params)


def zh(code, **params):
    return load_catalog("zh-TW")[code].format(**params)


class TimedRunner(FakeRunner):
    """A FakeRunner that also records each call's timeout."""

    def __init__(self, rules):
        super().__init__(rules)
        self.timeouts = []

    def run(self, argv, *, timeout, env=None, input_text=None, new_session=False):
        self.timeouts.append((list(argv), timeout))
        return super().run(argv, timeout=timeout, env=env, input_text=input_text, new_session=new_session)


class TtyIn(io.StringIO):
    def isatty(self):
        return True


class Base(unittest.TestCase):
    def setUp(self):
        old_umask = os.umask(0o022)      # folders the tests make are never group-writable, whatever the umask
        self.addCleanup(os.umask, old_umask)
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        env = mock.patch.dict(os.environ, {"VBSETUP_LANG": "en"})
        env.start()
        self.addCleanup(env.stop)
        for patch in (mock.patch.object(S, "ssh_tools", return_value=("ssh", "ssh-keygen")),
                      mock.patch.object(prereq.shutil, "which", side_effect=lambda n: "/usr/bin/" + n),
                      mock.patch.object(envfile, "local_port_free", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_cli(self, *argv, stdin="", runner=None, nt=False):
        out = io.StringIO()
        if isinstance(stdin, str):
            stdin = io.StringIO(stdin)
        self.runner = runner if runner is not None else TimedRunner([])
        code = cli.main(list(argv), runner=self.runner, stdin=stdin, stdout=out, nt=nt)
        return code, out.getvalue()

    # --- fixtures ---------------------------------------------------------------------------------------------
    def keys(self):
        d = self.home / ".ssh"
        d.mkdir(exist_ok=True)
        (d / "id_rsa").write_text("k", encoding="utf-8")
        (d / "id_rsa.pub").write_text(PUB + "\n", encoding="utf-8")

    def ssh_rules(self, passwordless=False, upload_result=None, pins_out=KH_OUT):
        st = self.ssh = {"pw": passwordless, "uploaded": 0}

        def upload(a):
            st["uploaded"] += 1
            if upload_result is not None:
                return upload_result
            st["pw"] = True
            return OK

        def batch(a):
            return Result(0, "edahost", "") if st["pw"] else Result(255, "", "Permission denied")
        return [
            (lambda a: "GlobalKnownHostsFile=none" in a, upload),
            (lambda a: a[0] == "ssh" and a[1:] == ["-V"], Result(0, "", "OpenSSH_9.0p1")),
            (lambda a: a[0] == "ssh" and "-G" in a, Result(0, "port 22\nuser alice", "")),
            (lambda a: a[0] == "ssh-keygen" and "-F" in a, Result(0, pins_out, "")),
            (lambda a: a[0] == "ssh-keygen", Result(0, PUB, "")),
            (lambda a: a[0] == "ssh" and "-p" in a and "BatchMode=yes" in a, batch),
            (lambda a: a[0] == "ssh" and "BatchMode=yes" in a, Result(0, "edahost", "")),
        ]

    def upload_envs(self):
        return [c[1] for c in self.runner.calls if "GlobalKnownHostsFile=none" in c[0]]

    def toolkit(self):
        return self.home / "virtuoso-toolkit"

    def client(self, nt=False, venv=True):
        """A fake installed client in the default toolkit; returns the CLI path."""
        bd = B.bridge_dir(self.toolkit())
        bd.mkdir(parents=True, exist_ok=True)
        (bd / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
        exe = paths.bridge_exe(bd, nt)
        if venv:
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text("", encoding="utf-8")
            paths.venv_python(bd, nt).write_text("", encoding="utf-8")
        return exe

    def write_env(self, text):
        p = paths.env_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return p

    def env_text(self):
        return paths.env_file().read_bytes().decode("utf-8")

    def backups(self):
        return sorted(paths.vb_dir().glob(".env.bak-*"))

    def bridge_runner(self, exe, show=SHOW_DEFAULT, extra=(), **results):
        def rule(a):
            if a[1:3] == ["profile", "show"]:
                return show
            return results.get(a[1], OK)
        return TimedRunner([(lambda a: a[0] == str(exe), rule), *extra])

    def log_text(self):
        try:
            return paths.log_file().read_text(encoding="utf-8")
        except OSError:
            return ""

    def make_zip(self, entries=GOOD_ZIP):
        z = self.home / "client.zip"
        with zipfile.ZipFile(z, "w") as zf:
            for name, data in entries.items():
                zf.writestr(name, data)
        return z


class BriefTests(Base):
    def test_linux_flow_check_connect_install_skills_status(self):
        self.keys()
        z = self.make_zip()
        sha = B.sha256_file(z)
        bd = B.bridge_dir(self.toolkit())
        exe, vpy = paths.bridge_exe(bd, False), paths.venv_python(bd, False)

        def make_venv(a):
            vpy.parent.mkdir(parents=True, exist_ok=True)
            vpy.write_text("", encoding="utf-8")
            return OK

        def pip(a):
            if "-e" in a:
                exe.write_text("", encoding="utf-8")
            return OK

        def vb(a):
            if a[1] == "init":
                self.assertEqual(a, [str(exe), "init", "alice@eda.example.com"])
                self.write_env("VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")
                return OK
            if a[1:3] == ["profile", "show"]:
                return SHOW_DEFAULT
            if a[1] == "status":
                return Result(0, "tunnel up\n[daemon] OK", "")
            raise AssertionError(a)
        runner = TimedRunner([
            PROBE,
            (lambda a: a[1:3] == ["-m", "venv"], make_venv),
            (lambda a: a[1:3] == ["-m", "pip"], pip),
            (lambda a: a[0] == str(exe), vb),
            *self.ssh_rules(),
        ])
        dest = self.home / "agent-skills"
        steps = [
            (["check"], ""),
            (CONNECT + ["--password-stdin", "--trust-fingerprint", FINGERPRINT, "--yes"], PW + "\n"),
            (["install-bridge", "--zip", str(z), "--sha256", sha, "--host", HOST, "--user", USER, "--yes"], ""),
            (["install-skills", "--agent", "claude", "--scope", "user", "--yes", "--dest", str(dest)], ""),
            (["status"], ""),
        ]
        out = ""
        for argv, stdin in steps:
            code, out = self.run_cli(*argv, stdin=stdin, runner=runner, nt=False)
            self.assertEqual(code, 0, (argv, out))
        self.assertIn(en("bridge.connected"), out)
        self.assertEqual(self.ssh["uploaded"], 1)
        self.assertTrue((bd / "pyproject.toml").is_file())
        self.assertEqual(paths.toolkit_record().read_bytes(), str(self.toolkit()).encode("utf-8"))
        self.assertTrue(any(p.is_dir() for p in dest.iterdir()))
        self.assertEqual(paths.env_file().read_text(encoding="utf-8"),
                         "VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")

    def test_connect_without_tty_or_stdin_password_stops(self):
        self.keys()
        r = TimedRunner(self.ssh_rules())
        with mock.patch.object(cli.getpass, "getpass", side_effect=AssertionError("getpass without a tty")):
            code, out = self.run_cli(*CONNECT, "--yes", stdin=io.StringIO(""), runner=r)
        self.assertEqual(code, 1)
        self.assertIn(en("ssh.need_password"), out)
        self.assertEqual(self.ssh["uploaded"], 0)

    def test_yes_does_not_skip_fingerprint(self):
        self.keys()
        # on a terminal the fingerprint question is still asked, and only yes sends the password
        for answer, code_wanted, uploads in (("n\n", 1, 0), ("y\n", 0, 1)):
            with mock.patch.object(cli.getpass, "getpass", return_value=PW):
                code, out = self.run_cli(*CONNECT, "--password-stdin", "--yes", stdin=TtyIn(answer),
                                         runner=TimedRunner(self.ssh_rules()))
            self.assertEqual(code, code_wanted, out)
            self.assertIn(FINGERPRINT, out)
            self.assertIn(en("connect.fp_confirm"), out)
            self.assertEqual(self.ssh["uploaded"], uploads)
        self.assertIn(en("ssh.ready", info="edahost"), out)

    def test_piped_input_without_flag_declines_and_names_the_flag(self):
        self.keys()
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--yes", stdin=PW + "\ny\nyes\n",
                                 runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 1)
        self.assertIn(FINGERPRINT, out)
        self.assertIn(en("ssh.fingerprint_needs_flag"), out)
        self.assertIn("--trust-fingerprint", en("ssh.fingerprint_needs_flag"))
        self.assertIn("--trust-fingerprint", zh("ssh.fingerprint_needs_flag"))
        self.assertNotIn(en("connect.fp_confirm"), out)
        self.assertIn(en("ssh.fingerprint_declined"), out)
        self.assertEqual(self.ssh["uploaded"], 0)
        self.assertEqual(self.upload_envs(), [])

    def test_flag_mismatch_with_piped_yes_declines(self):
        self.keys()
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--yes", "--trust-fingerprint", "SHA256:x",
                                 stdin=PW + "\ny\n", runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 1)
        self.assertIn(en("connect.fp_mismatch"), out)
        self.assertIn(FINGERPRINT, out)
        self.assertNotIn(en("connect.fp_confirm"), out)
        self.assertEqual(self.ssh["uploaded"], 0)
        # a terminal does not reopen the question either: the flag decides
        with mock.patch.object(cli.getpass, "getpass", return_value=PW):
            code, out = self.run_cli(*CONNECT, "--yes", "--trust-fingerprint", "SHA256:x", stdin=TtyIn("y\n"),
                                     runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 1)
        self.assertNotIn(en("connect.fp_confirm"), out)
        self.assertEqual(self.ssh["uploaded"], 0)

    def test_profile_add_delete_default(self):
        self.write_env(BASE_ENV)
        code, out = self.run_cli("profile", "add", "v2", "--host", HOST, "--user", USER, "--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env_text(), BASE_ENV + V2_BLOCK)
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.backups()[0].read_text(encoding="utf-8"), BASE_ENV)

        code, out = self.run_cli("profile", "default", "v2", "--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env_text(), BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")
        self.assertIn(en("profile.default_plan", name="v2"), out)

        code, out = self.run_cli("profile", "default", "default", "--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env_text(), BASE_ENV + V2_BLOCK)

        code, out = self.run_cli("profile", "delete", "v2", "--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env_text(), BASE_ENV)
        self.assertEqual(len(self.backups()), 4)
        self.assertEqual(self.runner.calls, [])          # no client installed: nothing to stop

    def test_zip_requires_sha256(self):
        z = self.make_zip()
        for extra in (["--zip", str(z)], ["--zip", str(z), "--sha256", "abc"],
                      ["--zip", str(z), "--sha256", "g" * 64], ["--sha256", "a" * 64]):
            code, out = self.run_cli("install-bridge", *extra, "--host", HOST, "--user", USER, "--yes")
            self.assertEqual(code, 2, (extra, out))
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.toolkit().exists())
        self.assertFalse(paths.env_file().exists())

    def test_lang_switch_changes_output(self):
        r = TimedRunner([(lambda a: True, OK)])
        with mock.patch.dict(os.environ):
            for key in ("VBSETUP_LANG", "LANG", "LC_ALL"):
                os.environ.pop(key, None)
            self.assertEqual(self.run_cli("lang", "en")[0], 0)
            code, out = self.run_cli("check", runner=r)
            self.assertEqual(code, 0)
            self.assertIn(en("check.ok"), out)
            self.assertEqual(self.run_cli("lang", "zh-TW")[0], 0)
            code, out = self.run_cli("check", runner=r)
        self.assertEqual(code, 0)
        self.assertIn(zh("check.ok"), out)
        self.assertNotIn(en("check.ok"), out)

    def test_password_not_in_log_after_connect(self):
        self.keys()
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--trust-fingerprint", FINGERPRINT, "--yes",
                                 stdin=PW + "\n", runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 0, out)
        self.assertEqual([e["VB_TEMP_ASKPASS"] for e in self.upload_envs()], [PW])
        log = self.log_text()
        self.assertIn(en("ssh.ready", info="edahost"), log)
        for text in (out, log):
            self.assertNotIn(PW, text)
        for argv, _env, input_text, _ns in self.runner.calls:
            self.assertFalse(any(PW in a for a in argv), argv)
            self.assertIsNone(input_text)
        # a failed upload that echoes the password must not leak it either
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--trust-fingerprint", FINGERPRINT, "--yes",
                                 stdin=PW + "\n",
                                 runner=TimedRunner(self.ssh_rules(upload_result=Result(255, "", "bad " + PW))))
        self.assertEqual(code, 1)
        self.assertIn("***", out)
        for text in (out, self.log_text()):
            self.assertNotIn(PW, text)


class ConnectTests(Base):
    def test_password_stdin_is_read_before_consent(self):
        self.keys()
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--trust-fingerprint", FINGERPRINT,
                                 stdin=PW + "\ny\n", runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 0, out)
        self.assertEqual([e["VB_TEMP_ASKPASS"] for e in self.upload_envs()], [PW])
        self.assertIn(en("cli.proceed"), out)

    def test_password_stdin_strips_only_the_line_end(self):
        self.keys()
        pw = " pw with spaces\t"
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--trust-fingerprint", FINGERPRINT,
                                 stdin=pw + "\r\nyes\r\n", runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 0, out)
        self.assertEqual([e["VB_TEMP_ASKPASS"] for e in self.upload_envs()], [pw])

    def test_consent_shows_plan_and_decline_writes_nothing(self):
        code, out = self.run_cli(*CONNECT, "--password-stdin", stdin=PW + "\nn\n",
                                 runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 1)
        self.assertIn(en("connect.plan", user=USER, host=HOST, port=22), out)
        self.assertIn(en("connect.plan_config"), out)
        self.assertIn(en("connect.plan_remote", host=HOST), out)
        self.assertIn(en("cli.declined"), out)
        self.assertFalse((self.home / ".ssh").exists())
        # end of input and Ctrl-C at the prompt both mean no
        self.assertEqual(self.run_cli(*CONNECT, stdin="", runner=TimedRunner(self.ssh_rules()))[0], 1)
        stdin = mock.Mock()
        stdin.readline.side_effect = KeyboardInterrupt
        stdin.isatty.return_value = False
        self.assertEqual(self.run_cli(*CONNECT, stdin=stdin, runner=TimedRunner(self.ssh_rules()))[0], 1)
        self.assertFalse((self.home / ".ssh").exists())

    def test_tty_password_uses_getpass(self):
        self.keys()
        with mock.patch.object(cli.getpass, "getpass", return_value=PW) as gp:
            code, out = self.run_cli(*CONNECT, "--yes", "--trust-fingerprint", FINGERPRINT, stdin=TtyIn(""),
                                     runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 0, out)
        gp.assert_called_once()
        self.assertNotIn(PW, gp.call_args[0][0] if gp.call_args[0] else "")
        self.assertEqual([e["VB_TEMP_ASKPASS"] for e in self.upload_envs()], [PW])

    def test_trust_fingerprint_exact_hash_or_entry_only(self):
        self.keys()
        hash_only = FINGERPRINT.split()[1]
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--yes", "--trust-fingerprint", " " + hash_only + " ",
                                 stdin=PW + "\n", runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 0, out)
        self.assertNotIn(en("connect.fp_confirm"), out)
        for wrong in (hash_only[:-1], hash_only.lower(), "SHA256:" + "A" * 43):
            code, out = self.run_cli(*CONNECT, "--password-stdin", "--yes", "--trust-fingerprint", wrong,
                                     stdin=PW + "\n", runner=TimedRunner(self.ssh_rules()))
            self.assertEqual(code, 1, wrong)
            self.assertIn(en("connect.fp_mismatch"), out)
            self.assertIn(FINGERPRINT, out)
            self.assertEqual(self.ssh["uploaded"], 0)
        # a mismatch with a piped yes still declines
        code, out = self.run_cli(*CONNECT, "--password-stdin", "--yes", "--trust-fingerprint", "SHA256:x",
                                 stdin=PW + "\ny\n", runner=TimedRunner(self.ssh_rules()))
        self.assertEqual(code, 1, out)
        self.assertEqual(self.ssh["uploaded"], 0)

    def test_jump_host_refusal_is_rendered_and_nothing_is_sent(self):
        self.keys()
        jump = (lambda a: a[:3] == ["ssh", "-G", "-p"], Result(0, "port 22\nproxyjump bastion.example.com", ""))
        with mock.patch.object(cli.getpass, "getpass", side_effect=AssertionError("password asked")):
            code, out = self.run_cli(*CONNECT, "--yes", "--trust-fingerprint", FINGERPRINT, stdin=TtyIn(""),
                                     runner=TimedRunner([jump, *self.ssh_rules()]))
        self.assertEqual(code, 1)
        self.assertIn(en("ssh.proxy_refused", host=HOST, pub="~/.ssh/id_rsa.pub"), out)
        self.assertNotIn("ssh.proxy_refused", out)
        self.assertEqual(self.ssh["uploaded"], 0)
        for lang in ("en", "zh-TW"):
            text = load_catalog(lang)["ssh.proxy_refused"]
            self.assertIn("{pub}", text)
            self.assertIn("authorized_keys", text)

    def test_non_utf8_ssh_config_stops_before_the_plan(self):
        self.keys()
        cfg = self.home / ".ssh" / "config"
        raw = "Host other\n    # café\n".encode("latin-1")
        cfg.write_bytes(raw)
        code, out = self.run_cli(*CONNECT, "--yes", stdin="", runner=TimedRunner(self.ssh_rules(passwordless=True)))
        self.assertEqual(code, 1)
        self.assertIn(en("ssh.config_not_utf8", path=str(cfg)), out)
        self.assertNotIn(en("connect.plan", user=USER, host=HOST, port=22), out)
        self.assertEqual(cfg.read_bytes(), raw)
        self.assertEqual([p for p in cfg.parent.iterdir() if ".bak-" in p.name], [])

    def test_port_mismatch_sentence_is_rendered(self):
        self.keys()
        (self.home / ".ssh" / "config").write_text(
            "Host eda.example.com\n    Port 2222\n    User alice\n", encoding="utf-8")
        plain = (lambda a: a[:2] == ["ssh", "-G"] and "-p" not in a, Result(0, "port 2222\nuser alice", ""))
        code, out = self.run_cli(*CONNECT, "--yes", runner=TimedRunner([plain, *self.ssh_rules(passwordless=True)]))
        self.assertEqual(code, 1)
        self.assertIn(en("ssh.config_port_mismatch"), out)
        self.assertNotIn("ssh.config_port_mismatch", out)
        self.assertNotIn("ssh.config_port_mismatch", self.log_text())

    def test_bad_target_is_usage_error(self):
        for argv in (["connect", "--host", "a b", "--user", USER], ["connect", "--host", HOST, "--user", "-x"],
                     CONNECT + ["--port", "0"], CONNECT + ["--port", "70000"], ["connect", "--host", HOST]):
            code, out = self.run_cli(*argv)
            self.assertEqual(code, 2, argv)
        self.assertEqual(self.runner.calls, [])


class InstallBridgeTests(Base):
    def install_runner(self, nt=False):
        bd = B.bridge_dir(self.toolkit())
        exe, vpy = paths.bridge_exe(bd, nt), paths.venv_python(bd, nt)
        return TimedRunner([
            (lambda a: a[0] == str(vpy) and a[1:] == ["-m", "pip", "--version"], OK),
            (lambda a: a[0] == str(vpy) and a[1:] == ["-c", "import virtuoso_bridge"], OK),
            (lambda a: a[0] == str(exe), OK),
        ])

    def test_existing_source_skips_install_source_even_with_zip(self):
        self.client()
        self.write_env("VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")
        z = self.make_zip()
        with mock.patch.object(B, "install_source") as inst:
            code, out = self.run_cli("install-bridge", "--zip", str(z), "--sha256", "A" * 64, "--yes",
                                     runner=self.install_runner())
        self.assertEqual(code, 0, out)
        inst.assert_not_called()
        self.assertIn(en("bridge.source_present", path=str(B.bridge_dir(self.toolkit()))), out)
        self.assertEqual(self.backups(), [])
        self.assertTrue(paths.toolkit_record().exists())

    def test_download_is_asked_first(self):
        self.write_env("VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")
        with mock.patch.object(B, "install_source") as inst:
            code, out = self.run_cli("install-bridge", stdin="n\n")
        self.assertEqual(code, 1)
        inst.assert_not_called()
        self.assertIn(B.BRIDGE_COMMIT, out)
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.toolkit().exists())

        def fake_install(toolkit, **kw):
            self.assertEqual(kw, {})
            self.client()
            return None
        with mock.patch.object(B, "install_source", side_effect=fake_install) as inst:
            code, out = self.run_cli("install-bridge", stdin="y\n", runner=self.install_runner())
        self.assertEqual(code, 0, out)
        inst.assert_called_once()
        self.assertEqual(inst.call_args[0][0], self.toolkit())

    def test_local_zip_goes_to_install_source_with_hash(self):
        z = self.make_zip()
        seen = {}

        def fake_install(toolkit, **kw):
            seen.update(kw)
            self.client()
            return None

        def init(a):
            self.write_env("VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")
            return OK
        exe = paths.bridge_exe(B.bridge_dir(self.toolkit()), False)
        r = TimedRunner([(lambda a: a[0] == str(exe) and a[1] == "init", init), (lambda a: True, OK)])
        with mock.patch.object(B, "install_source", side_effect=fake_install):
            code, out = self.run_cli("install-bridge", "--zip", str(z), "--sha256", " " + "ab" * 32 + " ",
                                     "--host", HOST, "--user", USER, stdin="y\n", runner=r)
        self.assertEqual(code, 0, out)
        self.assertEqual(seen, {"local_zip": z, "expected_sha256": "ab" * 32})
        self.assertIn(en("env.create_plan", path=str(paths.env_file()), user=USER, host=HOST), out)
        self.assertIn(en("env.created", path=str(paths.env_file())), out)

    def test_env_creation_is_listed_and_asked(self):
        z = self.make_zip()
        plan = en("env.create_plan", path=str(paths.env_file()), user=USER, host=HOST)
        cases = ((["--zip", str(z), "--sha256", B.sha256_file(z)], False, "n\n"),   # no source, local zip
                 ([], True, ""))                                                     # source present, end of input
        for extra, present, stdin in cases:
            if present:
                self.client()
            with mock.patch.object(B, "install_source") as inst:
                code, out = self.run_cli("install-bridge", *extra, "--host", HOST, "--user", USER, stdin=stdin)
            self.assertEqual(code, 1, out)
            self.assertIn(plan, out)
            self.assertIn(en("cli.declined"), out)
            inst.assert_not_called()
            self.assertEqual(self.runner.calls, [])
            self.assertFalse(paths.env_file().exists())
            self.assertFalse(paths.toolkit_record().exists())
            if not present:
                self.assertFalse(B.bridge_dir(self.toolkit()).exists())

    def test_env_absent_rules_are_usage_errors(self):
        for argv in (["install-bridge", "--yes"], ["install-bridge", "--host", HOST, "--yes"],
                     ["install-bridge", "--host", HOST, "--user", USER, "--profile", "v2", "--yes"],
                     ["install-bridge", "--host", HOST, "--user", USER, "--profile", "bad name", "--yes"]):
            code, out = self.run_cli(*argv)
            self.assertEqual(code, 2, argv)
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.toolkit().exists())

    def test_changed_connection_is_asked_then_updated_with_backup(self):
        self.client()
        before = "# keep\r\nVB_REMOTE_HOST=old.example.com\r\nVB_REMOTE_USER=alice\r\nVB_REMOTE_HOST_v2=x\r\n"
        self.write_env(before)
        code, out = self.run_cli("install-bridge", "--host", HOST, stdin="n\n", runner=self.install_runner())
        self.assertEqual(code, 1)
        self.assertEqual(self.env_text(), before)
        self.assertEqual(self.runner.calls, [])
        code, out = self.run_cli("install-bridge", "--host", HOST, "--user", USER, "--yes",
                                 runner=self.install_runner())
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env_text(), before.replace("old.example.com", HOST))
        self.assertEqual(len(self.backups()), 1)
        self.assertIn(en("env.backup", backup=str(self.backups()[0])), out)

    def test_named_profile_update_and_unknown_profile(self):
        self.client()
        self.write_env(BASE_ENV + V2_BLOCK)
        code, out = self.run_cli("install-bridge", "--profile", "v2", "--host", "new.example.com", "--yes",
                                 runner=self.install_runner())
        self.assertEqual(code, 0, out)
        self.assertIn("VB_REMOTE_HOST_v2=new.example.com\n", self.env_text())
        self.assertIn("VB_REMOTE_HOST=eda.example.com\n", self.env_text())
        code, out = self.run_cli("install-bridge", "--profile", "v9", "--host", HOST, "--yes")
        self.assertEqual(code, 1)
        self.assertIn(en("profile.unknown", name="v9"), out)

    def test_shared_toolkit_is_refused_before_any_question(self):
        self.write_env("VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")
        shared = str(self.toolkit().parent)
        with mock.patch.object(B, "reject_shared_tree",
                               side_effect=cli.VbError("fs.shared_refused", {"path": shared})):
            code, out = self.run_cli("install-bridge", stdin="y\n")
        self.assertEqual(code, 1)
        self.assertIn(en("fs.shared_refused", path=shared), out)
        self.assertNotIn(en("cli.proceed"), out)
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.toolkit().exists())

    def test_venv_and_package_messages(self):
        bd = B.bridge_dir(self.toolkit())
        self.client(venv=False)
        self.write_env("VB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n")
        exe, vpy = paths.bridge_exe(bd, True), paths.venv_python(bd, True)

        def venv(a):
            vpy.parent.mkdir(parents=True, exist_ok=True)
            vpy.write_text("", encoding="utf-8")
            return OK

        def pip(a):
            if "-e" in a:
                exe.write_text("", encoding="utf-8")
            return OK
        r = TimedRunner([(lambda a: a[1:3] == ["-m", "venv"], venv), (lambda a: a[1:3] == ["-m", "pip"], pip)])
        code, out = self.run_cli("install-bridge", "--yes", runner=r, nt=True)
        self.assertEqual(code, 0, out)
        self.assertIn(en("bridge.venv_created", path=str(bd / ".venv")), out)
        self.assertIn(en("bridge.package_installed"), out)
        self.assertEqual(paths.toolkit_record().read_bytes(), str(self.toolkit()).encode("utf-8"))


class BridgeCommandTests(Base):
    CASES = (("start", [], 90), ("stop", [], 30), ("status", [], 30), ("doctor", [], 45), ("eval", ["1+2"], 20))

    def test_commands_need_the_client(self):
        self.write_env(BASE_ENV)
        for name, extra, _t in self.CASES:
            code, out = self.run_cli(name, *extra, runner=TimedRunner([PROBE]))
            self.assertEqual(code, 1, name)
            self.assertIn(en("bridge.not_installed", path=str(paths.bridge_exe(B.bridge_dir(self.toolkit()), False))),
                          out)
        self.assertEqual([c for c in self.runner.calls if "virtuoso-bridge" in c[0][0]], [])

    def test_default_preflight_blocks_every_command(self):
        exe = self.client()
        self.write_env(BASE_ENV)
        for show in (Result(0, "resolved profile : v2", ""), Result(2, "", "unknown command")):
            for name, extra, _t in self.CASES:
                r = self.bridge_runner(exe, show=show, extra=[(lambda a: True, OK)])
                code, out = self.run_cli(name, *extra, runner=r)
                self.assertEqual(code, 1, name)
                self.assertIn(en("bridge.default_unconfirmed"), out)
                self.assertFalse(any(c[0][1] == name for c in r.calls if c[0][0] == str(exe)), name)

    def test_profile_name_is_matched_against_env_case_insensitively(self):
        exe = self.client()
        env = str(paths.env_file())
        self.write_env(BASE_ENV + V2_BLOCK)
        for name, extra, timeout in self.CASES:
            r = self.bridge_runner(exe, extra=[(lambda a: True, OK)])
            self.run_cli(name, *extra, "-p", "V2", runner=r)
            bridge_calls = [t for t in r.timeouts if t[0][0] == str(exe)]
            self.assertEqual(bridge_calls, [([str(exe), name, *extra, "-p", "v2", "--env", env], timeout)], name)

    def test_unknown_profile_never_calls_the_runner(self):
        exe = self.client()
        self.write_env(BASE_ENV + V2_BLOCK)
        for name, extra, _t in self.CASES:
            r = self.bridge_runner(exe, extra=[(lambda a: True, OK)])
            code, out = self.run_cli(name, *extra, "-p", "v9", runner=r)
            self.assertEqual(code, 1, name)
            self.assertIn(en("profile.unknown", name="v9"), out)
            self.assertEqual(r.calls, [], name)

    def test_timeouts_and_argv(self):
        exe = self.client()
        env = str(paths.env_file())
        self.write_env(BASE_ENV + V2_BLOCK)
        for name, extra, timeout in self.CASES:
            r = self.bridge_runner(exe, extra=[(lambda a: True, OK)])
            self.run_cli(name, *extra, runner=r)
            bridge_calls = [t for t in r.timeouts if t[0][0] == str(exe)]
            self.assertEqual(bridge_calls, [([str(exe), "profile", "show", "--env", env], 15),
                                            ([str(exe), name, *extra, "--env", env], timeout)])
            r = self.bridge_runner(exe, extra=[(lambda a: True, OK)])
            self.run_cli(name, *extra, "-p", "v2", runner=r)
            bridge_calls = [t for t in r.timeouts if t[0][0] == str(exe)]
            self.assertEqual(bridge_calls, [([str(exe), name, *extra, "-p", "v2", "--env", env], timeout)])

    def test_start_prints_load_line_and_hints(self):
        exe = self.client()
        self.write_env(BASE_ENV)
        line = 'load("/tmp/vb x/setup.il")'
        code, out = self.run_cli("start", runner=self.bridge_runner(exe, start=Result(0, "ok\n  " + line + "\n", "")))
        self.assertEqual(code, 0, out)
        self.assertIn(en("bridge.load_line", line=line), out)
        self.assertIn(en("bridge.switch_hint"), out)
        code, out = self.run_cli("start", runner=self.bridge_runner(exe, start=Result(1, "", "ssh failed")))
        self.assertEqual(code, 1)
        self.assertIn("ssh failed", out)

    def test_start_copy_tries_clipboard_tools_in_order(self):
        line = 'load("/tmp/vb/setup.il")'
        start = Result(0, line, "")
        for nt in (False, True):
            exe = self.client(nt=nt)
            self.write_env(BASE_ENV)
            with mock.patch.object(sys, "platform", "linux"):
                r = self.bridge_runner(exe, start=start, extra=[
                    (lambda a: "xclip" in " ".join(a) or a == ["clip"], OK), (lambda a: True, Result(127, "", ""))])
                code, out = self.run_cli("start", "--copy", runner=r, nt=nt)
            self.assertEqual(code, 0, out)
            clip_calls = [(c[0], c[2]) for c in r.calls if c[0][0] != str(exe)]
            if nt:
                self.assertEqual(clip_calls, [(["clip"], line)])
            else:
                self.assertEqual(clip_calls, [
                    (["sh", "-c", "exec wl-copy >/dev/null 2>&1"], line),
                    (["sh", "-c", "exec xclip -selection clipboard >/dev/null 2>&1"], line)])
            self.assertIn(en("bridge.copied"), out)
        # nothing works: the line is still printed
        exe = self.client(nt=False)
        with mock.patch.object(sys, "platform", "linux"):
            r = self.bridge_runner(exe, start=start, extra=[(lambda a: True, Result(1, "", ""))])
            code, out = self.run_cli("start", "--copy", runner=r, nt=False)
        self.assertEqual(code, 0)
        self.assertEqual(len([c for c in r.calls if c[0][0] == "sh"]), 3)
        self.assertIn(en("bridge.copy_unavailable"), out)
        self.assertIn(line, out)

    def test_status_summary_and_connected_rule(self):
        exe = self.client()
        self.write_env(BASE_ENV + "VB_REMOTE_USER=alice\n" + V2_BLOCK)
        code, out = self.run_cli("status", "-p", "v2",
                                 runner=self.bridge_runner(exe, status=Result(0, "[daemon] OK", "")))
        self.assertEqual(code, 0)
        self.assertIn(en("status.connection", name="v2", user=USER, host=HOST, remote="65076", local="65077"), out)
        self.assertLess(out.index(en("status.connection", name="v2", user=USER, host=HOST, remote="65076",
                                     local="65077")), out.index("[daemon] OK"))
        self.assertIn(en("bridge.connected"), out)
        code, out = self.run_cli("status", runner=self.bridge_runner(exe, status=Result(0, "tunnel only", "")))
        self.assertEqual(code, 0)
        self.assertNotIn(en("bridge.connected"), out)
        self.assertIn(en("bridge.not_connected"), out)
        code, out = self.run_cli("status", runner=self.bridge_runner(exe, status=Result(3, "[daemon] OK", "")))
        self.assertEqual(code, 1)
        self.assertNotIn(en("bridge.connected"), out)

    def test_doctor_needs_prereq_and_bridge(self):
        exe = self.client()
        self.write_env(BASE_ENV)
        code, out = self.run_cli("doctor", runner=self.bridge_runner(exe, extra=[PROBE]))
        self.assertEqual(code, 0, out)
        with mock.patch.object(prereq.shutil, "which", return_value=None):
            r = self.bridge_runner(exe, extra=[PROBE])
            code, out = self.run_cli("doctor", runner=r)
        self.assertEqual(code, 1)
        self.assertIn(en("prereq.missing", item="ssh"), out)
        self.assertTrue(any(c[0][1] == "doctor" for c in r.calls if c[0][0] == str(exe)))
        code, out = self.run_cli("doctor", runner=self.bridge_runner(exe, extra=[PROBE], doctor=Result(1, "", "")))
        self.assertEqual(code, 1)

    def test_eval_exit_code_and_raw_output_not_logged(self):
        exe = self.client()
        self.write_env(BASE_ENV)
        code, out = self.run_cli("eval", "1+2",
                                 runner=self.bridge_runner(exe, eval=Result(0, "raw-marker-3", "")))
        self.assertEqual(code, 0)
        self.assertIn("raw-marker-3", out)
        self.assertNotIn("raw-marker-3", self.log_text())
        code, out = self.run_cli("eval", "bad(", runner=self.bridge_runner(exe, eval=Result(1, "", "raw-err-9")))
        self.assertEqual(code, 1)
        self.assertIn("raw-err-9", out)
        self.assertNotIn("raw-err-9", self.log_text())

    def test_missing_env_file(self):
        self.client()
        code, out = self.run_cli("stop")
        self.assertEqual(code, 1)
        self.assertIn(en("env.missing", path=str(paths.env_file())), out)


class ProfileTests(Base):
    def test_add_asks_and_checks(self):
        code, out = self.run_cli("profile", "add", "v2", "--host", HOST, "--user", USER, "--yes")
        self.assertEqual(code, 1)
        self.assertIn(en("env.missing", path=str(paths.env_file())), out)
        self.write_env(BASE_ENV)
        code, out = self.run_cli("profile", "add", "v2", "--host", HOST, "--user", USER, stdin="n\n")
        self.assertEqual(code, 1)
        self.assertEqual(self.env_text(), BASE_ENV)
        self.assertIn(en("profile.add_plan", name="v2", user=USER, host=HOST, remote=65076, local=65077,
                         path=str(paths.env_file())), out)
        code, out = self.run_cli("profile", "add", "v2", "--host", HOST, "--user", USER, stdin="y\n")
        self.assertEqual(code, 0, out)
        code, out = self.run_cli("profile", "add", "V2", "--host", HOST, "--user", USER, "--yes")
        self.assertEqual(code, 1)
        self.assertIn(en("profile.exists", name="V2"), out)
        for bad in ("default", "a-b", "x" * 25):
            self.assertEqual(self.run_cli("profile", "add", bad, "--host", HOST, "--user", USER, "--yes")[0], 2)

    def test_delete_default_is_usage_error(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        for name in ("default", "DEFAULT"):
            self.assertEqual(self.run_cli("profile", "delete", name, "--yes")[0], 2)
        self.assertEqual(self.env_text(), BASE_ENV + V2_BLOCK)

    def test_delete_stops_tunnel_first(self):
        exe = self.client()
        env = str(paths.env_file())
        self.write_env(BASE_ENV + V2_BLOCK)
        r = self.bridge_runner(exe, stop=Result(1, "", "still running"))
        code, out = self.run_cli("profile", "delete", "v2", "--yes", runner=r)
        self.assertEqual(code, 1)
        self.assertIn(en("profile.stop_failed", name="v2"), out)
        self.assertEqual(self.env_text(), BASE_ENV + V2_BLOCK)
        self.assertEqual(r.timeouts, [([str(exe), "stop", "-p", "v2", "--env", env], 15)])
        code, out = self.run_cli("profile", "delete", "v2", stdin="n\n", runner=self.bridge_runner(exe))
        self.assertEqual(code, 1)
        self.assertEqual(self.runner.calls, [])
        code, out = self.run_cli("profile", "delete", "v2", stdin="y\n", runner=self.bridge_runner(exe))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.env_text(), BASE_ENV)
        code, out = self.run_cli("profile", "delete", "v2", "--yes")
        self.assertEqual(code, 1)
        self.assertIn(en("profile.unknown", name="v2"), out)

    def test_default_asks_and_warns(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        code, out = self.run_cli("profile", "default", "v2", stdin="")
        self.assertEqual(code, 1)
        self.assertEqual(self.env_text(), BASE_ENV + V2_BLOCK)
        warning = en("profile.default_plan", name="v2")
        self.assertIn(warning, out)
        self.assertIn("-p", warning)
        self.assertEqual(self.run_cli("profile", "default", "v9", "--yes")[0], 1)

    def test_non_utf8_env_is_a_message_not_a_traceback(self):
        p = paths.env_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes("# café\nVB_REMOTE_HOST=eda.example.com\n".encode("latin-1"))
        code, out = self.run_cli("profile", "list")
        self.assertEqual(code, 1)
        self.assertIn(en("env.not_utf8", path=str(p)), out)
        self.assertIn("UTF-8", en("env.not_utf8", path=str(p)))
        self.assertNotIn("Traceback", out)

    def test_list_marks_env_default(self):
        self.write_env(BASE_ENV + "VB_REMOTE_USER=alice\n" + V2_BLOCK + "VB_PROFILE=v2\n")
        code, out = self.run_cli("profile", "list")
        self.assertEqual(code, 0)
        self.assertIn(en("profile.row", marker=" ", name="default", user=USER, host=HOST, remote="-", local="-"), out)
        self.assertIn(en("profile.row", marker="*", name="v2", user=USER, host=HOST, remote="65076",
                         local="65077"), out)
        self.write_env(BASE_ENV + "VB_REMOTE_USER=alice\n" + V2_BLOCK)
        code, out = self.run_cli("profile", "list")
        self.assertIn(en("profile.row", marker="*", name="default", user=USER, host=HOST, remote="-", local="-"),
                      out)


class PassthroughTests(Base):
    def fake_kit(self, result):
        seen = []

        class Mod:
            @staticmethod
            def main(argv):
                seen.append(list(argv))
                print("from-kit")
                if isinstance(result, BaseException):
                    raise result
                return result
        return mock.patch.object(kit, "install_skills_module", return_value=Mod), seen

    def test_install_skills_passthrough_return_code(self):
        patch, seen = self.fake_kit(3)
        with patch:
            code, out = self.run_cli("install-skills", "--agent", "claude", "--dry-run", "-h")
        self.assertEqual(code, 3)
        self.assertEqual(seen, [["skills", "--agent", "claude", "--dry-run", "-h"]])
        self.assertIn("from-kit", out)
        patch, seen = self.fake_kit(SystemExit(2))
        with patch:
            self.assertEqual(self.run_cli("install-skills", "--agent", "nope")[0], 2)
        # the real module: its argparse error becomes the return code
        self.assertEqual(self.run_cli("install-skills", "--agent", "nope")[0], 2)

    def test_rules_passthrough(self):
        patch, seen = self.fake_kit(0)
        with patch:
            code, out = self.run_cli("rules", "--project", "p q", "--yes")
        self.assertEqual(code, 0)
        self.assertEqual(seen, [["rules", "--project", "p q", "--yes"]])

    def test_vnc_runs_script_in_terminal(self):
        with mock.patch.object(cli.subprocess, "call", return_value=0) as call:
            self.assertEqual(self.run_cli("vnc", "--port", "6080")[0], 0)
        call.assert_called_once_with([sys.executable, str(kit.vnc_script()), "--port", "6080"])
        with mock.patch.object(cli.subprocess, "call", return_value=5):
            self.assertEqual(self.run_cli("vnc")[0], 1)
        self.assertEqual(self.runner.calls, [])


class MiscTests(Base):
    def test_check_failure_and_english_log(self):
        with mock.patch.dict(os.environ, {"VBSETUP_LANG": "zh-TW"}):
            with mock.patch.object(prereq.shutil, "which", return_value=None):
                code, out = self.run_cli("check", runner=TimedRunner([(lambda a: True, OK)]))
        self.assertEqual(code, 1)
        self.assertIn(zh("prereq.missing", item="ssh"), out)
        self.assertIn(zh("check.failed"), out)
        log = self.log_text()
        self.assertIn("ERROR " + en("prereq.missing", item="ssh"), log)
        self.assertIn(en("check.failed"), log)
        self.assertNotIn(zh("check.failed"), log)

    def test_lang_current_and_bad_value(self):
        code, out = self.run_cli("lang")
        self.assertEqual(code, 0)
        self.assertIn(en("lang.current", lang="en"), out)
        self.assertEqual(self.run_cli("lang", "fr")[0], 2)
        self.assertFalse(paths.settings_file().exists())

    def test_help_and_usage(self):
        code, out = self.run_cli("--help")
        self.assertEqual(code, 0)
        for name in ("check", "connect", "install-bridge", "profile", "install-skills", "vnc", "lang"):
            self.assertIn(name, out)
        self.assertNotIn("help.", out)
        self.assertEqual(self.run_cli("connect", "--help")[0], 0)
        self.assertEqual(self.run_cli("no-such-command")[0], 2)
        self.assertEqual(self.run_cli("profile")[0], 2)
        self.assertEqual(self.run_cli()[0], 2)

    def test_default_unconfirmed_sentence_covers_any_command(self):
        for lang in ("en", "zh-TW"):
            text = load_catalog(lang)["bridge.default_unconfirmed"]
            self.assertIn("-p", text)
            self.assertIn("VB_PROFILE", text)
        self.assertNotIn("started or stopped", en("bridge.default_unconfirmed"))

    def test_sentences_name_the_real_command(self):
        for lang in ("en", "zh-TW"):
            for key, text in load_catalog(lang).items():
                self.assertNotRegex(text, r"\bvbsetup\b", (lang, key))
        for key in ("bridge.install_done", "bridge.not_installed", "bridge.start_failed", "env.missing",
                    "cli.env_missing_named", "profile.added"):
            self.assertIn("python3 installer ", load_catalog("en")[key], key)
            self.assertIn("python3 installer ", load_catalog("zh-TW")[key], key)
        self.assertEqual(cli.build_parser("en").prog, "python3 installer")
        code, out = self.run_cli("--help")
        self.assertTrue(out.startswith("usage: python3 installer "), out[:80])

    def test_default_set_points_to_p_not_status(self):
        for lang in ("en", "zh-TW"):
            text = load_catalog(lang)["profile.default_set"]
            self.assertIn("-p NAME", text)
            self.assertNotIn("status -p", text)
            self.assertNotIn("use status", text)
            self.assertIn("{name}", text)
        self.write_env(BASE_ENV + V2_BLOCK)
        code, out = self.run_cli("profile", "default", "v2", "--yes")
        self.assertEqual(code, 0, out)
        self.assertIn(en("profile.default_set", name="v2"), out)

    def test_not_yet_is_gone(self):
        self.assertNotIn("cli.not_yet", load_catalog("en"))
        self.assertNotIn("cli.not_yet", load_catalog("zh-TW"))


if __name__ == "__main__":
    unittest.main()
