"""vbsetup flows: the setup steps the command line and the window share, driven through a scripted Ui."""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest import mock

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, FakeUi, temp_home

from vbsetup import flows
from vbsetup.core import bridge as B
from vbsetup.core import envfile, paths
from vbsetup.core import sshsetup as S
from vbsetup.core.messages import VbError
from vbsetup.core.runner import Result

HOST, USER = "eda.example.com", "alice"
OK = Result(0, "", "")
BASE_ENV = "# mine\nVB_REMOTE_HOST=eda.example.com\nVB_REMOTE_USER=alice\n"
V2_BLOCK = ("\n# profile: v2\nVB_REMOTE_HOST_v2=eda.example.com\nVB_REMOTE_USER_v2=alice\n"
            "VB_REMOTE_PORT_v2=65076\nVB_LOCAL_PORT_v2=65077\n")


class Base(unittest.TestCase):
    def setUp(self):
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        env = mock.patch.dict(os.environ, {"VBSETUP_LANG": "en"})
        env.start()
        self.addCleanup(env.stop)
        for patch in (mock.patch.object(S, "ssh_tools", return_value=("ssh", "ssh-keygen")),
                      mock.patch.object(envfile, "local_port_free", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def home_entries(self):
        return sorted(os.listdir(self.home))

    def client(self):
        """A fake installed client in the default toolkit (POSIX layout); returns the CLI path."""
        bd = B.bridge_dir(self.home / "virtuoso-toolkit")
        exe = paths.bridge_exe(bd, False)
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text("", encoding="utf-8")
        (bd / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
        return exe

    def write_env(self, text):
        p = paths.env_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return p


class FlowTests(Base):
    def test_connect_declined_writes_nothing(self):
        runner = FakeRunner([(lambda a: a == ["ssh", "-V"], Result(0, "", "OpenSSH_9.0p1"))])
        ui = FakeUi(confirm=[False])
        self.assertEqual(flows.connect(runner, ui, HOST, 22, USER), 1)
        self.assertEqual(ui.kinds(), ["confirm"])
        plan = ui.asked[0][1]
        self.assertEqual([m.code for m in plan],
                         ["connect.plan", "connect.plan_key_new", "connect.plan_config", "connect.plan_remote"])
        self.assertEqual(plan[0].params, {"user": USER, "host": HOST, "port": 22})
        self.assertEqual(ui.codes()[-1], "cli.declined")
        self.assertEqual([c[0] for c in runner.calls], [["ssh", "-V"]])
        self.assertEqual(self.home_entries(), [])

    def test_install_bridge_without_env_declined_writes_nothing(self):
        # no source and no .env: the download is asked first, then the new .env; a no to either stops it all
        for answers, kinds in ((dict(download=[False]), ["download"]),
                               (dict(download=[True], confirm=[False]), ["download", "confirm"])):
            runner = FakeRunner([])
            ui = FakeUi(**answers)
            with mock.patch.object(B, "install_source") as inst:
                code = flows.install_bridge(runner, ui, host=HOST, user=USER, profile=None, toolkit=None,
                                            zip_path=None, sha256=None, nt=False)
            self.assertEqual(code, 1, kinds)
            self.assertEqual(ui.kinds(), kinds)
            self.assertEqual(ui.asked[0][1], B.BRIDGE_COMMIT)
            self.assertIn("bridge.download_plan", ui.codes())
            if len(kinds) == 2:
                self.assertEqual([m.code for m in ui.asked[1][1]], ["env.create_plan"])
            self.assertEqual(ui.codes()[-1], "cli.declined")
            inst.assert_not_called()
            self.assertEqual(runner.calls, [])
            self.assertEqual(self.home_entries(), [])

    def test_start_is_not_run_when_the_default_preflight_fails(self):
        exe = self.client()
        self.write_env(BASE_ENV)
        for show in (Result(0, "resolved profile : v2", ""), Result(2, "", "unknown command")):
            runner = FakeRunner([(lambda a: a[0] == str(exe) and a[1:3] == ["profile", "show"], show),
                                 (lambda a: True, OK)])
            ui = FakeUi()
            with self.assertRaises(VbError) as cm:
                flows.bridge_cmd(runner, ui, "start", None, nt=False)
            self.assertEqual(cm.exception.msg.code, "bridge.default_unconfirmed")
            self.assertFalse(any(c[0][1] == "start" for c in runner.calls))
            self.assertEqual(ui.lines, [])

    def test_start_hands_the_load_line_to_the_ui(self):
        exe = self.client()
        self.write_env(BASE_ENV + V2_BLOCK)
        line = 'load("/tmp/vb/setup.il")'
        runner = FakeRunner([(lambda a: a[0] == str(exe), Result(0, "ok\n" + line + "\n", ""))])
        ui = FakeUi()
        self.assertEqual(flows.bridge_cmd(runner, ui, "start", "V2", nt=False), 0)
        self.assertEqual(ui.lines, [line])
        self.assertEqual([c[0] for c in runner.calls],
                         [[str(exe), "start", "-p", "v2", "--env", str(paths.env_file())]])
        self.assertEqual(ui.asked, [])

    def test_profiles_overview(self):
        self.assertEqual(flows.profiles_overview(), [])
        self.write_env(BASE_ENV + V2_BLOCK + "VB_PROFILE=v2\n")
        rows = [dict(name="default", host=HOST, user=USER, remote_port="", local_port="", is_default=False),
                dict(name="v2", host=HOST, user=USER, remote_port="65076", local_port="65077", is_default=True)]
        self.assertEqual(flows.profiles_overview(), rows)
        self.write_env(BASE_ENV + V2_BLOCK)
        rows[0]["is_default"], rows[1]["is_default"] = True, False
        self.assertEqual(flows.profiles_overview(), rows)


class InputTests(Base):
    """A window has no exit code 2: every flow checks its own inputs before it runs or asks anything."""

    def assert_refused(self, code, call):
        runner, ui = FakeRunner([]), FakeUi(confirm=[True], download=[True])
        with self.assertRaises(VbError) as cm:
            call(runner, ui)
        self.assertEqual(cm.exception.msg.code, code)
        self.assertEqual(runner.calls, [])
        self.assertEqual(ui.asked, [])

    def test_connect_rejects_bad_values_before_any_runner_call(self):
        for host, user, port, code in (("a b", USER, 22, "cli.bad_host"), ("", USER, 22, "cli.bad_host"),
                                       (HOST, "-x", 22, "cli.bad_user"), (HOST, USER, 0, "cli.bad_port"),
                                       (HOST, USER, 70000, "cli.bad_port"), (HOST, USER, "x", "cli.bad_port")):
            self.assert_refused(code, lambda r, ui: flows.connect(r, ui, host, port, user))
        self.assertEqual(self.home_entries(), [])

    def test_localhost_and_loopback_are_valid_hosts(self):
        """An agent on the Virtuoso host itself installs the bridge through SSH to its own machine."""
        for host in ("localhost", "127.0.0.1", "::1"):
            flows.check_target(host, USER, 22)

    def test_other_flows_reject_bad_values(self):
        self.write_env(BASE_ENV + V2_BLOCK)
        z = self.home / "client.zip"
        z.write_bytes(b"zip")

        def install(**kw):
            args = dict(host=None, user=None, profile=None, toolkit=None, zip_path=None, sha256=None, nt=False)
            args.update(kw)
            return lambda r, ui: flows.install_bridge(r, ui, **args)
        cases = (
            ("cli.bad_host", install(host="a b")),
            ("profile.bad_name", install(profile="bad name")),
            ("cli.zip_sha256_pair", install(zip_path=str(z))),
            ("cli.zip_sha256_pair", install(sha256="a" * 64)),
            ("cli.bad_sha256", install(zip_path=str(z), sha256="g" * 64)),
            ("cli.zip_missing", install(zip_path=str(self.home / "none.zip"), sha256="a" * 64)),
            ("profile.bad_name", lambda r, ui: flows.profile_add(ui, "a-b", HOST, USER)),
            ("cli.bad_user", lambda r, ui: flows.profile_add(ui, "v3", HOST, "-x")),
            ("cli.default_not_deletable", lambda r, ui: flows.profile_delete(r, ui, "Default", nt=False)),
            ("profile.bad_name", lambda r, ui: flows.profile_default(ui, "x" * 25)),
            ("profile.bad_name", lambda r, ui: flows.bridge_cmd(r, ui, "stop", "a b", nt=False)),
        )
        for code, call in cases:
            self.assert_refused(code, call)
        self.assertEqual(paths.env_file().read_text(encoding="utf-8"), BASE_ENV + V2_BLOCK)


if __name__ == "__main__":
    unittest.main()
