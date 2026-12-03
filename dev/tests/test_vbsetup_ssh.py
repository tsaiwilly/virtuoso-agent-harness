"""vbsetup ssh: version-aware options, host config text, key choice and passwordless checks."""
import base64
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, temp_home

from vbsetup.core import paths
from vbsetup.core import sshsetup as S
from vbsetup.core.messages import Msg, VbError, render
from vbsetup.core.runner import Result

HOST, USER = "eda.example.com", "alice"
OLD, NEW = (7, 4), (8, 9)


def block(hc, pub, ident="~/.ssh/id_rsa", port=22, nl="\n"):
    lines = ["Host " + HOST, "    HostName " + HOST, "    Port %d" % port, "    User " + USER,
             "    IdentityFile " + ident, "    IdentitiesOnly yes", "    StrictHostKeyChecking " + hc,
             "    HostKeyAlgorithms +ssh-rsa", "    %s +ssh-rsa" % pub,
             "    KexAlgorithms +diffie-hellman-group1-sha1", "    Ciphers +aes128-cbc", ""]
    return nl.join(lines)


class TestVersionOptions(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(S.parse_version("OpenSSH_for_Windows_9.5p1, LibreSSL 3.8.2"), (9, 5))
        self.assertEqual(S.parse_version("OpenSSH_7.4p1, OpenSSL"), (7, 4))
        self.assertEqual(S.parse_version("garbage"), (0, 0))

    def test_openssh_version_reads_stdout_and_stderr(self):
        r = FakeRunner([(lambda a: a == ["ssh", "-V"], Result(0, "", "OpenSSH_8.9p1 Ubuntu"))])
        self.assertEqual(S.openssh_version(r, "ssh"), (8, 9))

    def test_options_by_version(self):
        self.assertEqual(S.host_check(OLD), "yes")
        self.assertEqual(S.pubkey_option(OLD), "PubkeyAcceptedKeyTypes")
        self.assertEqual(S.host_check(NEW), "accept-new")
        self.assertEqual(S.pubkey_option(NEW), "PubkeyAcceptedAlgorithms")
        self.assertEqual(S.host_check((7, 6)), "accept-new")
        self.assertEqual(S.pubkey_option((8, 5)), "PubkeyAcceptedAlgorithms")

    def test_batch_argv_exact(self):
        self.assertEqual(S.batch_argv("ssh", NEW, HOST, 2222, USER), [
            "ssh", "-p", "2222", "-o", "BatchMode=yes", "-o", "ForwardAgent=no",
            "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=10",
            "-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa",
            "-o", "KexAlgorithms=+diffie-hellman-group1-sha1", "-o", "Ciphers=+aes128-cbc",
            "alice@eda.example.com", "hostname"])
        self.assertIn("PubkeyAcceptedKeyTypes=+ssh-rsa", S.legacy_options(OLD))


class TestUpdateConfig(unittest.TestCase):
    def test_update_config_inserts_block_first_when_absent(self):
        out = S.update_host_config("Host other\n    User bob\n", HOST, 22, USER, "~/.ssh/id_rsa", NEW)
        self.assertEqual(out, block("accept-new", "PubkeyAcceptedAlgorithms") + "\nHost other\n    User bob\n")
        self.assertEqual(S.update_host_config("", HOST, 22, USER, "~/.ssh/id_rsa", OLD),
                         block("yes", "PubkeyAcceptedKeyTypes") + "\n")

    def test_update_config_fills_missing_and_fixes_no(self):
        orig = ("# c\nhost EDA.Example.com\n    HostName x\n    StrictHostKeyChecking no\n"
                "    User alice\n\nHost other\n    Port 9\n")
        out = S.update_host_config(orig, HOST, 2222, USER, "~/.ssh/id_rsa_vb", NEW)
        self.assertEqual(out, (
            "# c\nhost EDA.Example.com\n    IdentityFile ~/.ssh/id_rsa_vb\n    HostKeyAlgorithms +ssh-rsa\n"
            "    PubkeyAcceptedAlgorithms +ssh-rsa\n    KexAlgorithms +diffie-hellman-group1-sha1\n"
            "    Ciphers +aes128-cbc\n    Port 2222\n"
            "    HostName x\n    StrictHostKeyChecking accept-new\n"
            "    User alice\n\nHost other\n    Port 9\n"))
        # a block that already has everything is untouched
        full = block("accept-new", "PubkeyAcceptedAlgorithms")
        self.assertEqual(S.update_host_config(full, HOST, 22, USER, "~/.ssh/id_rsa", NEW), full)
        # "off" also becomes the version's value
        off = S.update_host_config(full.replace("accept-new", "off"), HOST, 22, USER, "~/.ssh/id_rsa", OLD)
        self.assertIn("    StrictHostKeyChecking yes", off)

    def test_update_config_renames_pubkey_option_for_old_ssh(self):
        full = block("yes", "PubkeyAcceptedAlgorithms")
        out = S.update_host_config(full, HOST, 22, USER, "~/.ssh/id_rsa", OLD)
        self.assertIn("    PubkeyAcceptedKeyTypes +ssh-rsa", out)
        self.assertNotIn("PubkeyAcceptedAlgorithms", out)
        # not renamed for new ssh
        self.assertEqual(S.update_host_config(full, HOST, 22, USER, "~/.ssh/id_rsa", NEW)
                         .count("PubkeyAcceptedAlgorithms"), 1)

    def test_update_config_keeps_crlf_and_other_hosts(self):
        orig = "Host other\r\n    User bob\r\n"
        out = S.update_host_config(orig, HOST, 22, USER, "~/.ssh/id_rsa", NEW)
        self.assertEqual(out, block("accept-new", "PubkeyAcceptedAlgorithms", nl="\r\n") + "\r\n" + orig)
        existing = "Host eda.example.com\r\n    HostName x\r\nHost other\r\n    Port 9\r\n"
        out = S.update_host_config(existing, HOST, 22, USER, "~/.ssh/id_rsa", NEW)
        self.assertNotIn("\n", out.replace("\r\n", ""))
        self.assertTrue(out.endswith("Host other\r\n    Port 9\r\n"))
        self.assertEqual(out.count("Port 9"), 1)
        # exact match only: another host name that merely starts the same is not this host
        out = S.update_host_config("Host eda.example.com.cn\n    Port 1\n", HOST, 22, USER, "~/.ssh/id_rsa", NEW)
        self.assertTrue(out.startswith("Host eda.example.com\n"))


class TestKeys(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vbkeys "))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_choose_key_uses_id_rsa_vb_when_passphrase_protected(self):
        (self.tmp / "id_rsa").write_text("k")
        (self.tmp / "id_rsa.pub").write_text("p")
        locked = FakeRunner([(lambda a: a[1:4] == ["-y", "-P", ""], Result(1, "", "incorrect passphrase"))])
        c = S.choose_key(locked, "ssh-keygen", self.tmp)
        self.assertEqual((c.priv, c.pub, c.identity_ref),
                         (self.tmp / "id_rsa_vb", self.tmp / "id_rsa_vb.pub", "~/.ssh/id_rsa_vb"))
        self.assertEqual(locked.calls[0][0], ["ssh-keygen", "-y", "-P", "", "-f", str(self.tmp / "id_rsa")])
        ok = FakeRunner([(lambda a: True, Result(0, "ssh-rsa AAA", ""))])
        c = S.choose_key(ok, "ssh-keygen", self.tmp)
        self.assertEqual((c.priv, c.identity_ref), (self.tmp / "id_rsa", "~/.ssh/id_rsa"))

    def test_choose_key_without_pair_uses_id_rsa_and_skips_keygen(self):
        (self.tmp / "id_rsa").write_text("k")
        r = FakeRunner([])
        c = S.choose_key(r, "ssh-keygen", self.tmp)
        self.assertEqual(c.identity_ref, "~/.ssh/id_rsa")
        self.assertEqual(r.calls, [])

    def test_ensure_key_generates_and_verifies(self):
        choice = S.KeyChoice(self.tmp / "id_rsa", self.tmp / "id_rsa.pub", "~/.ssh/id_rsa")
        r = FakeRunner([(lambda a: True, Result(0, "", ""))])
        self.assertTrue(S.ensure_key(r, "ssh-keygen", choice, HOST, USER))
        self.assertEqual([c[0] for c in r.calls], [
            ["ssh-keygen", "-t", "rsa", "-b", "3072", "-f", str(choice.priv), "-N", "", "-C", "alice@eda.example.com"],
            ["ssh-keygen", "-y", "-P", "", "-f", str(choice.priv)]])
        bad = FakeRunner([(lambda a: "-t" in a, Result(1, "", "boom"))])
        with self.assertRaises(VbError) as cm:
            S.ensure_key(bad, "ssh-keygen", choice, HOST, USER)
        self.assertEqual(cm.exception.msg.code, "ssh.keygen_failed")
        badv = FakeRunner([(lambda a: "-t" in a, Result(0, "", "")), (lambda a: True, Result(1, "", "x"))])
        with self.assertRaises(VbError):
            S.ensure_key(badv, "ssh-keygen", choice, HOST, USER)

    def test_ensure_key_returns_false_when_key_exists(self):
        choice = S.KeyChoice(self.tmp / "id_rsa", self.tmp / "id_rsa.pub", "~/.ssh/id_rsa")
        choice.priv.write_text("k")
        choice.pub.write_text("p")
        r = FakeRunner([])
        self.assertFalse(S.ensure_key(r, "ssh-keygen", choice, HOST, USER))
        self.assertEqual(r.calls, [])


class TestChecks(unittest.TestCase):
    def test_check_batch(self):
        r = FakeRunner([(lambda a: True, Result(0, "banner\nedahost", ""))])
        self.assertEqual(S.check_batch(r, "ssh", NEW, HOST, 22, USER), (True, "edahost"))
        self.assertEqual(r.calls[0][0], S.batch_argv("ssh", NEW, HOST, 22, USER))
        r = FakeRunner([(lambda a: True, Result(0, "", ""))])
        self.assertEqual(S.check_batch(r, "ssh", NEW, HOST, 22, USER), (True, HOST))
        r = FakeRunner([(lambda a: True, Result(255, "o", "denied"))])
        self.assertEqual(S.check_batch(r, "ssh", NEW, HOST, 22, USER), (False, "denied"))
        r = FakeRunner([(lambda a: True, Result(255, "o", ""))])
        self.assertEqual(S.check_batch(r, "ssh", NEW, HOST, 22, USER), (False, "o"))

    def test_plain_check_rejects_port_mismatch(self):
        for res, port in ((Result(0, "user alice\nport 22\n", ""), 2222), (Result(255, "port 22", "bad"), 22),
                          (Result(0, "port 22220", ""), 2222)):           # 2222 must not match "port 22220"
            r = FakeRunner([(lambda a: "-G" in a, res)])
            with self.assertRaises(VbError) as cm:
                S.check_plain_config(r, "ssh", NEW, HOST, port, USER)
            self.assertEqual(cm.exception.msg.code, "ssh.config_port_mismatch")
            self.assertEqual(len(r.calls), 1)
            self.assertNotIn("ssh.config_port_mismatch", str(cm.exception))

    def test_plain_check_runs_hostname_after_matching_port(self):
        r = FakeRunner([(lambda a: "-G" in a, Result(0, "port 2222\r\nuser alice", "")),
                        (lambda a: True, Result(0, "h", ""))])
        self.assertEqual(S.check_plain_config(r, "ssh", NEW, HOST, 2222, USER), (True, "h"))
        self.assertEqual(r.calls[0][0], ["ssh", "-G", "alice@eda.example.com"])
        self.assertEqual(r.calls[1][0], [
            "ssh", "-o", "BatchMode=yes", "-o", "ForwardAgent=no", "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ConnectTimeout=10", "alice@eda.example.com", "hostname"])
        r = FakeRunner([(lambda a: "-G" in a, Result(0, "port 22", "")),
                        (lambda a: True, Result(255, "", "denied"))])
        self.assertEqual(S.check_plain_config(r, "ssh", NEW, HOST, 22, USER), (False, "denied"))


KEYB64 = "dmItdGVzdC1ob3N0LWtleS1ieXRlcy0wMTIzNDU2Nzg5"   # base64 of b"vb-test-host-key-bytes-0123456789"
FINGERPRINT = "ssh-rsa SHA256:G8Q+AleGCZlAuBmwGsV4OBL+rnuhpKv/BaO7+fGR8wo"
PW = "pw-Secr3t!"
KH_OUT = "# Host eda.example.com found: line 1\neda.example.com ssh-rsa " + KEYB64 + "\n"
PUB = "ssh-rsa AAAAB3Nza-test alice@eda.example.com"
ASKPASS = Path(S.__file__).with_name("askpass.py")


class TestPins(unittest.TestCase):
    def test_fingerprint_format(self):
        r = FakeRunner([(lambda a: True, Result(0, KH_OUT, ""))])
        pins, fps = S.known_host_pins(r, "ssh-keygen", Path("kh"), HOST, 22)
        self.assertEqual(fps, [FINGERPRINT])
        self.assertEqual(pins, "eda.example.com ssh-rsa %s\n" % KEYB64)
        self.assertEqual(r.calls[0][0], ["ssh-keygen", "-F", HOST, "-f", "kh"])

    def test_port_lookup_name_and_bad_base64_skipped(self):
        out = "[eda.example.com]:2222 ssh-rsa !!!notbase64\n[eda.example.com]:2222 ssh-ed25519 %s\n" % KEYB64
        r = FakeRunner([(lambda a: True, Result(0, out, ""))])
        pins, fps = S.known_host_pins(r, "ssh-keygen", Path("kh"), HOST, 2222)
        self.assertEqual(r.calls[0][0][2], "[eda.example.com]:2222")
        self.assertEqual(pins, "[eda.example.com]:2222 ssh-ed25519 %s\n" % KEYB64)
        self.assertEqual(len(fps), 1)

    def test_known_hosts_marker_rejected(self):
        r = FakeRunner([(lambda a: True, Result(0, "@cert-authority eda.example.com ssh-rsa %s\n" % KEYB64, ""))])
        with self.assertRaises(VbError) as cm:
            S.known_host_pins(r, "ssh-keygen", Path("kh"), HOST, 22)
        self.assertEqual(cm.exception.msg.code, "ssh.known_hosts_marker")

    def test_no_records_or_failed_command_is_no_pinned_key(self):
        for res in (Result(1, "", ""), Result(0, "# nothing\n", ""), Result(1, KH_OUT, "")):
            with self.assertRaises(VbError) as cm:
                S.known_host_pins(FakeRunner([(lambda a: True, res)]), "ssh-keygen", Path("kh"), HOST, 22)
            self.assertEqual(cm.exception.msg.code, "ssh.no_pinned_key")


class TestRemoteCmdAndAskpass(unittest.TestCase):
    def test_remote_cmd_has_no_raw_key(self):
        cmd = S.remote_authorize_cmd(PUB)
        self.assertTrue(cmd.startswith('sh -c \'mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh" && K=$(printf "%s" "'))
        self.assertNotIn("AAAAB3Nza", cmd)
        self.assertIn(base64.b64encode((PUB + "\n").encode()).decode(), cmd)
        self.assertTrue(cmd.endswith(
            '" | base64 -d) && touch "$HOME/.ssh/authorized_keys" && chmod 600 "$HOME/.ssh/authorized_keys" && '
            '(grep -qxF "$K" "$HOME/.ssh/authorized_keys" || printf "%s\\n" "$K" >> "$HOME/.ssh/authorized_keys")\''))

    def test_askpass_script_prints_env(self):
        env = dict(os.environ, VB_TEMP_ASKPASS=PW)
        p = subprocess.run([sys.executable, str(ASKPASS)], env=env, capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (0, PW.encode()))
        env.pop("VB_TEMP_ASKPASS")
        p = subprocess.run([sys.executable, str(ASKPASS)], env=env, capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (0, b""))

    def test_write_askpass_contents(self):
        tmp = Path(tempfile.mkdtemp(prefix="vbap "))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        bat = S.write_askpass(tmp, True)
        self.assertEqual(bat.suffix, ".bat")
        self.assertEqual(bat.read_bytes(), b'@echo off\r\n"%VB_ASKPASS_PY%" "%VB_ASKPASS_SCRIPT%"\r\n')
        sh = S.write_askpass(tmp, False)
        self.assertEqual(sh.read_text(), "#!/bin/sh\nexec %s %s\n" % (
            shlex.quote(sys.executable), shlex.quote(str(ASKPASS.resolve()))))
        if os.name != "nt":
            self.assertEqual(sh.stat().st_mode & 0o777, 0o700)

    def test_write_askpass_quotes_awkward_paths(self):
        tmp = Path(tempfile.mkdtemp(prefix="vbap "))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        odd_exe = '/opt/py $HOME/`id`/a"b\\c/python'
        odd_file = '/opt/x $y/`z`/q"r\\s/sshsetup.py'
        with mock.patch.object(sys, "executable", odd_exe), mock.patch.object(S, "__file__", odd_file):
            sh = S.write_askpass(tmp, False)
        expected = Path(odd_file).with_name("askpass.py").resolve()
        self.assertEqual(sh.read_text(), "#!/bin/sh\nexec %s %s\n" % (shlex.quote(odd_exe), shlex.quote(str(expected))))

    def test_askpass_script_utf8_bytes_and_silent_stderr(self):
        pw = "pw-S\U0001f600密cret"
        env = dict(os.environ, VB_TEMP_ASKPASS=pw)
        env.pop("PYTHONUTF8", None)
        env["PYTHONIOENCODING"] = "ascii"   # a text-mode stdout could not carry this password
        p = subprocess.run([sys.executable, str(ASKPASS)], env=env, capture_output=True)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, pw.encode("utf-8"), b""))

    def test_askpass_module_has_future_import_and_no_vbsetup(self):
        text = ASKPASS.read_text(encoding="utf-8")
        self.assertIn("from __future__ import annotations", text)
        self.assertNotIn("import vbsetup", text)
        self.assertNotIn("from vbsetup", text)


class TestUpload(unittest.TestCase):
    def setUp(self):
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        self.tmp = Path(tempfile.mkdtemp(prefix="vbup "))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.pub = self.tmp / "id_rsa.pub"
        self.pub.write_text(PUB + "\n")
        self.seen = {}

    def runner(self, result=Result(0, "", "")):
        """A FakeRunner whose rule records what the child process would have seen."""
        def rule(argv):
            env = self.fake.calls[-1][1]
            script = Path(env["SSH_ASKPASS"])
            pins_text = [x for x in argv if x.startswith("UserKnownHostsFile=")][0].split("=", 1)[1].strip(chr(34))
            pins_path = Path(pins_text)
            self.seen = {"script": script.read_text(), "pins": pins_path.read_text(),
                         "dir": script.parent, "pins_path": pins_text}
            if os.name != "nt":
                self.seen["modes"] = (script.stat().st_mode & 0o777, pins_path.stat().st_mode & 0o777,
                                      script.parent.stat().st_mode & 0o777)
            return result
        self.fake = FakeRunner([(lambda a: True, rule)])
        return self.fake

    def test_isolation_options_by_version(self):
        base = ["-o", "ProxyCommand=none", "-o", "ControlMaster=no", "-o", "ControlPath=none",
                "-o", "PermitLocalCommand=no", "-o", "ClearAllForwardings=yes", "-o", "ForwardX11=no",
                "-o", "ForwardAgent=no"]
        self.assertEqual(S.isolation_options(NEW), base + ["-o", "KnownHostsCommand=none"])
        self.assertEqual(S.isolation_options((8, 5)), base + ["-o", "KnownHostsCommand=none"])
        self.assertEqual(S.isolation_options((8, 4)), base)
        self.assertEqual(S.isolation_options(OLD), base)

    def test_upload_argv_and_env_exact(self):
        r = self.runner()
        S.upload_key(r, "ssh", NEW, HOST, 2222, USER, PW, self.pub, "pinsline\n", nt=False)
        argv, env, _inp, new_session = r.calls[0]
        self.assertEqual(argv, [
            "ssh", "-p", "2222", "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
            "-o", "ConnectTimeout=15", "-o", "NumberOfPasswordPrompts=1",
            "-o", "ProxyCommand=none", "-o", "ControlMaster=no", "-o", "ControlPath=none",
            "-o", "PermitLocalCommand=no", "-o", "ClearAllForwardings=yes", "-o", "ForwardX11=no",
            "-o", "ForwardAgent=no", "-o", "KnownHostsCommand=none",
            "-o", "UserKnownHostsFile=\"" + self.seen["pins_path"] + "\"", "-o", "GlobalKnownHostsFile=none",
            *S.legacy_options(NEW), "alice@eda.example.com", S.remote_authorize_cmd(PUB)])
        self.assertEqual(argv.count("ForwardAgent=no"), 1)
        self.assertNotIn("\\", self.seen["pins_path"])
        self.assertEqual(sorted(env), ["SSH_ASKPASS", "SSH_ASKPASS_REQUIRE", "VB_TEMP_ASKPASS"])
        self.assertEqual((env["VB_TEMP_ASKPASS"], env["SSH_ASKPASS_REQUIRE"]), (PW, "force"))
        self.assertTrue(self.seen["script"].startswith("#!/bin/sh"))
        self.assertFalse(new_session)
        self.assertEqual(self.seen["pins"], "pinsline\n")
        self.assertNotIn(PW, self.seen["script"])
        if os.name != "nt":
            self.assertEqual(self.seen["modes"], (0o700, 0o600, 0o700))
        r = self.runner()
        S.upload_key(r, "ssh", (8, 4), HOST, 22, USER, PW, self.pub, "p\n", nt=False)
        self.assertNotIn("KnownHostsCommand=none", r.calls[0][0])
        self.assertIn("ProxyCommand=none", r.calls[0][0])

    def test_windows_env_and_ascii_bat(self):
        raw = {}

        def rule(argv):
            script = Path(self.fake.calls[-1][1]["SSH_ASKPASS"])
            raw["bytes"] = script.read_bytes()
            return Result(0, "", "")
        self.fake = FakeRunner([(lambda a: True, rule)])
        S.upload_key(self.fake, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=True)
        env = self.fake.calls[0][1]
        self.assertEqual(sorted(env), ["SSH_ASKPASS", "SSH_ASKPASS_REQUIRE", "VB_ASKPASS_PY",
                                       "VB_ASKPASS_SCRIPT", "VB_TEMP_ASKPASS"])
        self.assertEqual(env["VB_ASKPASS_PY"], sys.executable)
        self.assertEqual(env["VB_ASKPASS_SCRIPT"], str(ASKPASS.resolve()))
        raw["bytes"].decode("ascii")
        self.assertNotIn(sys.executable.encode(), raw["bytes"])
        self.assertNotIn(PW.encode(), raw["bytes"])

    def test_pins_path_quoted_when_temp_dir_has_a_space(self):
        spaced = Path(tempfile.mkdtemp(prefix="vb spaced "))
        self.addCleanup(shutil.rmtree, str(spaced), True)
        self.assertIn(" ", str(paths.vb_dir()))          # the POSIX location is under the (spaced) test home
        saved = tempfile.tempdir
        tempfile.tempdir = str(spaced)
        try:
            for nt in (False, True):
                r = self.runner()
                S.upload_key(r, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=nt)
                elem = [x for x in r.calls[0][0] if x.startswith("UserKnownHostsFile=")][0]
                self.assertIn(" ", elem)
                self.assertTrue(elem.startswith('UserKnownHostsFile="') and elem.endswith('"'))
                self.assertNotIn("\\", elem)
        finally:
            tempfile.tempdir = saved

    def test_posix_askpass_runs_from_the_private_vb_dir(self):
        chmods = []
        real_chmod = os.chmod

        def spy(path, mode, *a, **kw):
            chmods.append((Path(path), mode))
            return real_chmod(path, mode, *a, **kw)
        with mock.patch.object(S.os, "chmod", side_effect=spy):
            r = self.runner()
            S.upload_key(r, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=False)
        script_dir = self.seen["dir"]
        self.assertEqual(script_dir.parent, paths.vb_dir())
        self.assertTrue(script_dir.name.startswith("vb-askpass-"))
        self.assertIn((script_dir, 0o700), chmods)
        self.assertFalse(script_dir.exists())
        if os.name != "nt":
            self.assertEqual(self.seen["modes"][2], 0o700)
        # Windows keeps the system temp folder
        r = self.runner()
        S.upload_key(r, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=True)
        self.assertNotEqual(self.seen["dir"].parent, paths.vb_dir())
        self.assertEqual(self.seen["dir"].parent, Path(tempfile.gettempdir()))

    def test_old_ssh_posix_uses_new_session_and_display(self):
        for display_in, expected in (("host:1", "host:1"), (None, ":0")):
            saved = os.environ.get("DISPLAY")
            if display_in is None:
                os.environ.pop("DISPLAY", None)
            else:
                os.environ["DISPLAY"] = display_in
            try:
                r = self.runner()
                S.upload_key(r, "ssh", OLD, HOST, 22, USER, PW, self.pub, "p\n", nt=False)
            finally:
                if saved is None:
                    os.environ.pop("DISPLAY", None)
                else:
                    os.environ["DISPLAY"] = saved
            env, new_session = r.calls[0][1], r.calls[0][3]
            self.assertTrue(new_session)
            self.assertEqual(env["DISPLAY"], expected)
            self.assertEqual(sorted(env), ["DISPLAY", "SSH_ASKPASS", "SSH_ASKPASS_REQUIRE", "VB_TEMP_ASKPASS"])

    def test_old_ssh_windows_refuses(self):
        r = FakeRunner([])
        with self.assertRaises(VbError) as cm:
            S.upload_key(r, "ssh", OLD, HOST, 22, USER, PW, self.pub, "p\n", nt=True)
        self.assertEqual(cm.exception.msg.code, "ssh.askpass_unsupported")
        self.assertEqual(r.calls, [])

    def test_temp_files_removed_on_failure_and_success(self):
        r = self.runner(Result(255, "", "denied for password %s" % PW))
        with self.assertRaises(VbError) as cm:
            S.upload_key(r, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=False)
        self.assertEqual(cm.exception.msg.code, "ssh.upload_failed")
        self.assertEqual(cm.exception.msg.level, "error")
        detail = cm.exception.msg.params["detail"]
        self.assertNotIn(PW, detail)
        self.assertIn("***", detail)
        self.assertNotIn(PW, str(cm.exception))
        self.assertFalse(self.seen["dir"].exists())
        r = self.runner()
        S.upload_key(r, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=False)
        self.assertFalse(self.seen["dir"].exists())

    def test_temp_dir_removed_when_runner_raises(self):
        seen = {}

        def boom(argv):
            seen["dir"] = Path(self.fake.calls[-1][1]["SSH_ASKPASS"]).parent
            raise VbError("run.timeout", {"cmd": "ssh", "seconds": 30})
        self.fake = FakeRunner([(lambda a: True, boom)])
        with self.assertRaises(VbError):
            S.upload_key(self.fake, "ssh", NEW, HOST, 22, USER, PW, self.pub, "p\n", nt=False)
        self.assertFalse(seen["dir"].exists())


class ConnectBase(unittest.TestCase):
    def setUp(self):
        self.emitted = []
        patch = mock.patch.object(S, "ssh_tools", return_value=("ssh", "ssh-keygen"))
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, passwordless=False, pins_out=KH_OUT, upload=None, plain_ok=True, version="OpenSSH_9.0p1",
             effective=Result(0, "port 22\nuser alice", "")):
        st = {"pw": passwordless, "uploaded": 0}
        self.state = st
        self.captured = []

        def upload_rule(a):
            st["uploaded"] += 1
            env = self.runner.calls[-1][1]
            pins = [x for x in a if x.startswith("UserKnownHostsFile=")][0].split("=", 1)[1].strip(chr(34))
            self.captured += [Path(env["SSH_ASKPASS"]).read_text(), Path(pins).read_text()]
            if upload is not None:
                return upload
            st["pw"] = True
            return Result(0, "", "")

        def batch(a):
            return Result(0, "edahost", "") if st["pw"] else Result(255, "", "Permission denied")

        def plain(a):
            return Result(0, "edahost", "") if plain_ok else Result(255, "", "plain denied")
        self.runner = FakeRunner([
            (lambda a: "GlobalKnownHostsFile=none" in a, upload_rule),
            (lambda a: a[1:] == ["-V"], Result(0, "", version)),
            (lambda a: "-G" in a, effective),
            (lambda a: a[0] == "ssh-keygen" and "-F" in a, Result(0, pins_out, "")),
            (lambda a: a[0] == "ssh-keygen", Result(0, PUB, "")),
            (lambda a: "-p" in a and "BatchMode=yes" in a, batch),
            (lambda a: "BatchMode=yes" in a, plain),
        ])
        return self.runner

    def keys(self, home):
        d = Path(home) / ".ssh"
        d.mkdir(exist_ok=True)
        (d / "id_rsa").write_text("k")
        (d / "id_rsa.pub").write_text(PUB + "\n")
        return d

    def call(self, runner, *, consent=True, confirm=True, password=PW):
        self.asked = {"consent": [], "confirm": [], "pw": 0}

        def c(plan):
            self.asked["consent"].append(plan)
            return consent

        def f(lookup, fps):
            self.asked["confirm"].append((lookup, fps))
            return confirm

        def g():
            self.asked["pw"] += 1
            return password
        return S.connect(runner, HOST, 22, USER, consent=c, confirm_fingerprints=f,
                         get_password=g, emit=self.emitted.append)


class TestConnect(ConnectBase):
    def test_connect_declined_writes_nothing(self):
        with temp_home() as home:
            r = self.make()
            self.assertFalse(self.call(r, consent=False))
            self.assertFalse((Path(home) / ".ssh").exists())
            self.assertEqual(self.asked["pw"], 0)
            plan = self.asked["consent"][0]
            self.assertEqual((plan.host, plan.port, plan.user, plan.key_exists, plan.config_changes),
                             (HOST, 22, USER, False, True))
            self.assertFalse(any(c[0][:2] == ["ssh-keygen", "-t"] for c in r.calls))

    def test_connect_already_passwordless(self):
        with temp_home() as home:
            d = self.keys(home)
            (d / "config").write_text(block("accept-new", "PubkeyAcceptedAlgorithms"))
            r = self.make(passwordless=True)
            self.assertTrue(self.call(r))
            self.assertEqual(self.asked["pw"], 0)
            self.assertEqual(self.asked["confirm"], [])
            self.assertEqual(self.state["uploaded"], 0)
            self.assertFalse(self.asked["consent"][0].config_changes)
            self.assertEqual([p.name for p in d.iterdir() if p.name.startswith("config.bak")], [])

    def test_connect_writes_config_with_backup_only_on_change(self):
        with temp_home() as home:
            d = self.keys(home)
            (d / "config").write_text("Host other\n    User bob\n")
            self.assertTrue(self.call(self.make(passwordless=True)))
            self.assertTrue((d / "config").read_text().startswith("Host eda.example.com\n"))
            self.assertEqual(len([p for p in d.iterdir() if p.name.startswith("config.bak")]), 1)

    def config_message(self):
        """The one message about writing ~/.ssh/config, rendered in each language."""
        found = [m for m in self.emitted if m.code.startswith("ssh.config_")]
        self.assertEqual(len(found), 1, [m.code for m in self.emitted])
        return {lang: render(found[0], lang) for lang in ("en", "zh-TW")}

    def test_config_message_without_backup(self):
        """No ~/.ssh/config before: nothing was backed up, so the message names no backup (no empty 'Backup: ')."""
        with temp_home() as home:
            self.keys(home)
            self.assertTrue(self.call(self.make(passwordless=True)))
            shown = self.config_message()
            self.assertNotIn("Backup", shown["en"])
            self.assertNotIn("備份", shown["zh-TW"])
            self.assertIn("~/.ssh/config", shown["en"])
        self.emitted.clear()
        with temp_home() as home:                      # an earlier file: its backup is named
            d = self.keys(home)
            (d / "config").write_text("Host other\n    User bob\n")
            self.assertTrue(self.call(self.make(passwordless=True)))
            backup = [p for p in d.iterdir() if p.name.startswith("config.bak")][0]
            shown = self.config_message()
            self.assertIn("Backup: " + str(backup), shown["en"])
            self.assertIn(str(backup), shown["zh-TW"])

    def test_connect_creates_ssh_dir_and_key(self):
        with temp_home() as home:
            r = self.make(passwordless=True)
            self.assertTrue(self.call(r))
            self.assertTrue((Path(home) / ".ssh" / "config").exists())
            self.assertTrue(any(c[0][:2] == ["ssh-keygen", "-t"] for c in r.calls))

    def test_plain_config_failure_after_batch(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(passwordless=True, plain_ok=False)
            with self.assertRaises(VbError) as cm:
                self.call(r)
            self.assertEqual(cm.exception.msg.code, "ssh.plain_config_failed")
            self.assertEqual(cm.exception.msg.params, {"detail": "plain denied"})

    def test_no_password_emits_need_password(self):
        with temp_home() as home:
            self.keys(home)
            self.assertFalse(self.call(self.make(), password=None))
            self.assertIn(("ssh.need_password", "warn"), [(m.code, m.level) for m in self.emitted])
            self.assertEqual(self.asked["confirm"], [])

    def test_fingerprint_declined(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make()
            self.assertFalse(self.call(r, confirm=False))
            self.assertEqual(self.asked["confirm"], [(HOST, [FINGERPRINT])])
            self.assertEqual(self.state["uploaded"], 0)
            self.assertIn("ssh.fingerprint_declined", [m.code for m in self.emitted])

    def test_unreadable_or_non_utf8_config_stops_before_the_plan(self):
        for kind, code in (("dir", "ssh.config_unreadable"), ("latin-1", "ssh.config_not_utf8")):
            with temp_home() as home:
                d = self.keys(home)
                cfg = d / "config"
                if kind == "dir":
                    cfg.mkdir()                       # unreadable as a file on every platform
                else:
                    cfg.write_bytes("Host other\n    # café\n".encode("latin-1"))
                before = cfg.read_bytes() if kind != "dir" else None
                with self.assertRaises(VbError) as cm:
                    self.call(self.make(passwordless=True))
                self.assertEqual(cm.exception.msg.code, code)
                self.assertEqual(cm.exception.msg.params["path"], str(cfg))
                if kind == "dir":
                    self.assertTrue(cm.exception.msg.params["detail"])
                    self.assertTrue(cfg.is_dir())
                else:
                    self.assertEqual(cfg.read_bytes(), before)
                self.assertEqual(self.asked["consent"], [])
                self.assertEqual([p.name for p in d.iterdir() if ".bak-" in p.name], [])

    def test_port_mismatch_is_its_own_message(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(passwordless=True, effective=Result(0, "port 2222\nuser alice", ""))
            with self.assertRaises(VbError) as cm:
                self.call(r)
            self.assertEqual(cm.exception.msg.code, "ssh.config_port_mismatch")

    def test_jump_host_or_proxy_command_refuses_before_the_password(self):
        cases = (Result(0, "port 22\nuser alice\nproxyjump bastion.example.com\n", ""),
                 Result(0, "port 22\nProxyCommand ssh -W %h:%p bastion.example.com\n", ""),
                 Result(0, "port 22\nproxycommand none\nproxyjump alice@bastion.example.com:2222\n", ""),
                 Result(255, "", "ssh: bad configuration"))
        for effective in cases:
            with temp_home() as home:
                self.keys(home)
                r = self.make(effective=effective)
                with self.assertRaises(VbError) as cm:
                    self.call(r)
                self.assertEqual(cm.exception.msg.code, "ssh.proxy_refused", effective)
                self.assertEqual(cm.exception.msg.params["host"], HOST)
                self.assertEqual(cm.exception.msg.params["pub"], "~/.ssh/id_rsa.pub")
                self.assertEqual((self.asked["pw"], self.asked["confirm"]), (0, []))
                self.assertEqual(self.state["uploaded"], 0)
                self.assertIn(["ssh", "-G", "-p", "22", "alice@eda.example.com"], [c[0] for c in r.calls])

    def test_failing_effective_config_command_refuses(self):
        def boom(argv):
            raise VbError("run.timeout", {"cmd": "ssh", "seconds": 10})
        with temp_home() as home:
            self.keys(home)
            r = self.make(effective=Result(0, "", ""))
            r.rules.insert(0, (lambda a: a[1:3] == ["-G", "-p"], boom))
            with self.assertRaises(VbError) as cm:
                self.call(r)
            self.assertEqual(cm.exception.msg.code, "ssh.proxy_refused")
            self.assertEqual(self.asked["pw"], 0)

    def test_proxy_none_proceeds(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(effective=Result(0, "port 22\nproxycommand none\nproxyjump none\n", ""))
            self.assertTrue(self.call(r))
            self.assertEqual(self.state["uploaded"], 1)

    def test_no_pins_no_password_sent(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(pins_out="")
            with self.assertRaises(VbError) as cm:
                self.call(r)
            self.assertEqual(cm.exception.msg.code, "ssh.no_pinned_key")
            self.assertEqual(self.asked["pw"], 1)
            self.assertEqual(self.state["uploaded"], 0)
            self.assertEqual(self.asked["confirm"], [])

    def test_old_ssh_emits_strict_old_warning(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(passwordless=True, version="OpenSSH_7.4p1")
            self.assertTrue(self.call(r))
            self.assertEqual([m.level for m in self.emitted if m.code == "ssh.strict_old"], ["warn"])

    def test_old_ssh_on_windows_refuses_before_asking_anything(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(version="OpenSSH_7.4p1")
            with mock.patch.object(S, "_is_nt", return_value=True):
                with self.assertRaises(VbError) as cm:
                    self.call(r)
            self.assertEqual(cm.exception.msg.code, "ssh.askpass_unsupported")
            self.assertEqual((self.asked["pw"], self.asked["confirm"]), (0, []))
            self.assertEqual(self.state["uploaded"], 0)

    def test_old_ssh_on_posix_still_asks_for_the_password(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(version="OpenSSH_8.2p1")
            with mock.patch.object(S, "_is_nt", return_value=False):
                self.assertTrue(self.call(r))
            self.assertEqual(self.asked["pw"], 1)
            self.assertEqual(self.state["uploaded"], 1)
            upload = [c for c in r.calls if "GlobalKnownHostsFile=none" in c[0]][0]
            self.assertTrue(upload[3])                        # new session for an askpass without a terminal
            self.assertTrue(Path(upload[1]["SSH_ASKPASS"]).name.endswith(".sh"))

    def test_missing_ssh(self):
        with mock.patch.object(S, "ssh_tools", return_value=(None, "ssh-keygen")):
            with self.assertRaises(VbError) as cm:
                self.call(FakeRunner([]))
        self.assertEqual(cm.exception.msg.code, "prereq.missing_ssh")

    def test_upload_then_batch_still_failing_raises(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make(upload=Result(0, "", ""))     # upload "succeeds" but passwordless never opens
            with self.assertRaises(VbError) as cm:
                self.call(r)
            self.assertEqual(cm.exception.msg.code, "ssh.batch_failed")

    def test_password_never_in_argv_files_or_log(self):
        with temp_home() as home:
            self.keys(home)
            r = self.make()
            self.assertTrue(self.call(r))
            self.assertEqual(self.state["uploaded"], 1)
            for argv, _env, input_text, _ns in r.calls:
                self.assertFalse(any(PW in a for a in argv), argv)
                self.assertIsNone(input_text)
            self.assertEqual(len(self.captured), 2)
            for text in self.captured:
                self.assertNotIn(PW, text)
            for m in self.emitted:
                self.assertNotIn(PW, repr(m))
        # an upload that echoes the password back: it must not leak through the exception either
        with temp_home() as home:
            self.keys(home)
            r = self.make(upload=Result(255, "", "bad password %s" % PW))
            with self.assertRaises(VbError) as cm:
                self.call(r)
            self.assertNotIn(PW, str(cm.exception))
            self.assertNotIn(PW, repr(cm.exception.msg))
            for m in self.emitted:
                self.assertNotIn(PW, repr(m))


class TestTestOnly(ConnectBase):
    def test_test_only_writes_nothing(self):
        with temp_home() as home:
            r = self.make(passwordless=True)
            self.assertTrue(S.test_only(r, HOST, 22, USER, self.emitted.append))
            self.assertFalse((Path(home) / ".ssh").exists())
            self.assertTrue(self.emitted)
            r = self.make(passwordless=False)
            self.assertFalse(S.test_only(r, HOST, 22, USER, self.emitted.append))
            self.assertEqual(self.emitted[-1].level, "warn")
            r = self.make(passwordless=True, effective=Result(0, "port 2222", ""))
            self.assertFalse(S.test_only(r, HOST, 22, USER, self.emitted.append))
            self.assertEqual(self.emitted[-1], Msg("ssh.config_port_mismatch", "warn", {}))


if __name__ == "__main__":
    unittest.main()
