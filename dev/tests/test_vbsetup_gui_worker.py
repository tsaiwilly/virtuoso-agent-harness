"""vbsetup gui_worker: a flow on a background thread whose questions are asked on the window thread."""
from __future__ import annotations

import gc
import os
import subprocess
import sys
import threading
import time
import unittest
import weakref
from pathlib import Path
from unittest import mock

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)
from vbsetup_fakes import FakeRunner, temp_home

from vbsetup import flows, gui_worker
from vbsetup.core import envfile, paths, prereq
from vbsetup.core import sshsetup as S
from vbsetup.core.messages import Msg, VbError, render
from vbsetup.core.runner import Result
from vbsetup.gui_worker import Worker

WAIT = 10.0
HOST, USER = "eda.example.com", "alice"
PW = "pw-Secr3t!"
KEYB64 = "dmItdGVzdC1ob3N0LWtleS1ieXRlcy0wMTIzNDU2Nzg5"
KH_OUT = "# Host eda.example.com found: line 1\neda.example.com ssh-rsa " + KEYB64 + "\n"
PUB = "ssh-rsa AAAAB3Nza-test alice@eda.example.com"
OK = Result(0, "", "")
PLAN = Msg("connect.plan", "info", {"user": USER, "host": HOST, "port": 22})


class Prompter:
    """The window side: records which thread each call ran on, answers from a script."""

    def __init__(self, confirm=True, password=None, fingerprints=False, download=True):
        self.answers = {"confirm": confirm, "password": password, "fingerprints": fingerprints,
                        "download": download}
        self.threads = []
        self.shown = []
        self.raws = []
        self.lines = []
        self.asked = []

    def _note(self, kind, detail=None):
        self.threads.append(threading.get_ident())
        self.asked.append((kind, detail))
        return self.answers[kind]

    def confirm(self, plan):
        return self._note("confirm", list(plan))

    def password(self):
        return self._note("password")

    def fingerprints(self, lookup, fps):
        return self._note("fingerprints", (lookup, list(fps)))

    def download(self, commit):
        return self._note("download", commit)

    def show(self, msg):
        self.threads.append(threading.get_ident())
        self.shown.append(msg)

    def show_raw(self, text):
        self.threads.append(threading.get_ident())
        self.raws.append(text)

    def loaded(self, line):
        self.threads.append(threading.get_ident())
        self.lines.append(line)


class Base(unittest.TestCase):
    def setUp(self):
        home_cm = temp_home()
        self.home = Path(home_cm.__enter__())
        self.addCleanup(home_cm.__exit__, None, None, None)
        self.main = threading.get_ident()
        self.posted = []
        self.lock = threading.Lock()
        self.done = []

    def post(self, fn):
        with self.lock:
            self.posted.append(fn)

    def worker(self, prompter=None):
        self.prompter = prompter or Prompter()
        w = Worker(self.post, self.prompter)
        self.addCleanup(w.shutdown, 2.0)
        return w

    def pump(self, until, timeout=WAIT):
        """Run posted callables on this (the main) thread until until() holds."""
        end = time.monotonic() + timeout
        while not until():
            with self.lock:
                batch, self.posted = self.posted, []
            for fn in batch:
                fn()
            if not batch:
                if time.monotonic() > end:
                    self.fail("timed out waiting")
                time.sleep(0.005)

    def run_flow(self, w, fn):
        self.assertTrue(w.start(fn, self.done.append))
        self.pump(lambda: bool(self.done))
        result = self.done[-1]
        self.done.clear()
        return result

    def log_text(self):
        p = paths.log_file()
        return p.read_text(encoding="utf-8") if p.exists() else ""


class WorkerTests(Base):
    def test_prompt_roundtrip_on_main_thread(self):
        w = self.worker(Prompter(confirm=True, password=PW, fingerprints=True, download=True))
        got = {}

        def flow(ui):
            got["confirm"] = ui.confirm([PLAN])
            got["password"] = ui.get_password()
            got["fps"] = ui.confirm_fingerprints("eda.example.com", ["ssh-rsa SHA256:x"])
            got["download"] = ui.ask_download("abc123")
            ui.emit(Msg("check.ok", "ok"))
            ui.raw("bridge says hi")
            ui.loaded('load("x")')
            got["thread"] = threading.get_ident()
            return 0
        self.assertEqual(self.run_flow(w, flow), 0)
        self.assertEqual(got["confirm"], True)
        self.assertEqual(got["password"], PW)
        self.assertEqual(got["fps"], True)
        self.assertEqual(got["download"], True)
        self.assertNotEqual(got["thread"], self.main)
        self.assertEqual(set(self.prompter.threads), {self.main})
        self.assertEqual([k for k, _ in self.prompter.asked], ["confirm", "password", "fingerprints", "download"])
        self.assertEqual(self.prompter.asked[2][1], ("eda.example.com", ["ssh-rsa SHA256:x"]))
        self.assertEqual([m.code for m in self.prompter.shown], ["check.ok"])
        self.assertEqual(self.prompter.raws, ["bridge says hi"])
        self.assertEqual(self.prompter.lines, ['load("x")'])

    def test_no_overlap(self):
        w = self.worker()
        gate = threading.Event()
        started = threading.Event()

        def slow(ui):
            started.set()
            gate.wait(WAIT)
            return 0
        self.assertFalse(w.busy)
        self.assertTrue(w.start(slow, self.done.append))
        self.assertTrue(started.wait(WAIT))
        self.assertTrue(w.busy)
        self.assertFalse(w.start(lambda ui: 0, self.done.append))
        gate.set()
        self.pump(lambda: bool(self.done))
        self.assertEqual(self.done, [0])
        self.assertFalse(w.busy)
        self.assertTrue(w.start(lambda ui: 3, self.done.append))   # free again
        self.pump(lambda: len(self.done) == 2)
        self.assertEqual(self.done, [0, 3])

    def test_shutdown_answers_no_and_joins(self):
        w = self.worker()
        got = {}

        def flow(ui):
            got["confirm"] = ui.confirm([PLAN])
            got["password"] = ui.get_password()      # asked after shutdown began: no post
            got["fps"] = ui.confirm_fingerprints("h", [])
            got["download"] = ui.ask_download("c")
            return 0
        self.assertTrue(w.start(flow, self.done.append))
        end = time.monotonic() + WAIT
        while not self.posted and time.monotonic() < end:
            time.sleep(0.005)
        self.assertEqual(len(self.posted), 1)          # the question is waiting; nobody pumps
        began = time.monotonic()
        w.shutdown()
        self.assertLess(time.monotonic() - began, 5.0)
        self.assertFalse(w.busy)
        self.assertEqual(got, {"confirm": False, "password": None, "fps": False, "download": False})
        self.assertEqual(len(self.posted), 2)          # the first question and on_done; later ones not posted
        # the question posted before shutdown is not shown when it is pumped afterwards
        self.pump(lambda: bool(self.done))
        self.assertEqual(self.prompter.asked, [])
        self.assertFalse(w.start(lambda ui: 0, self.done.append))

    def test_exception_becomes_message_and_code_1(self):
        w = self.worker()

        def vb(ui):
            raise VbError("env.missing", {"path": "p"})
        self.assertEqual(self.run_flow(w, vb), 1)
        self.assertEqual([m.code for m in self.prompter.shown], ["env.missing"])

        def boom(ui):
            raise RuntimeError("it broke")
        self.assertEqual(self.run_flow(w, boom), 1)
        self.assertEqual(self.prompter.shown[-1], Msg("cli.failed", "error", {"detail": "it broke"}))

        def blank(ui):
            raise KeyError()
        self.assertEqual(self.run_flow(w, blank), 1)
        self.assertEqual(self.prompter.shown[-1].params, {"detail": "KeyError"})
        self.assertEqual(len(self.prompter.shown), 3)
        self.assertEqual(set(self.prompter.threads), {self.main})
        log = self.log_text()
        self.assertIn(render(Msg("cli.failed", "error", {"detail": "it broke"}), "en"), log)
        self.assertNotIn("Traceback", log)

    def test_password_not_retained(self):
        w = self.worker(Prompter(password=PW))
        box = {}

        def flow(ui):
            box["ui"] = ui
            return 0 if ui.get_password() == PW else 5
        self.assertEqual(self.run_flow(w, flow), 0)
        # the test's prompter (the window side) is scripted with the password; the worker's own state is not
        for obj in (w, box["ui"]):
            for name, value in vars(obj).items():
                if value is self.prompter or value is w:
                    continue
                self.assertNotIn(PW, repr(getattr(value, "__dict__", value)), name)
        self.assertEqual(w._pending, [])

    def test_logging_of_shown_messages_only(self):
        w = self.worker(Prompter(confirm=True, password=PW))

        def flow(ui):
            ui.emit(Msg("check.ok", "ok"))
            ui.confirm([PLAN])
            ui.get_password()
            ui.raw("RAW BRIDGE OUTPUT")
            ui.loaded('load("zzz")')
            return 0
        self.run_flow(w, flow)
        log = self.log_text()
        self.assertIn(" OK " + render(Msg("check.ok", "ok"), "en"), log)
        self.assertIn(render(PLAN, "en"), log)
        self.assertIn(render(Msg("bridge.load_line", "ok", {"line": 'load("zzz")'}), "en"), log)
        self.assertNotIn("RAW BRIDGE OUTPUT", log)
        self.assertNotIn(PW, log)

    def test_prompter_error_does_not_hang_the_flow(self):
        class Bad(Prompter):
            def confirm(self, plan):
                raise RuntimeError("dialog broke")
        w = self.worker(Bad())
        got = {}

        def flow(ui):
            got["c"] = ui.confirm([])
            return 0
        self.assertEqual(self.run_flow(w, flow), 0)
        self.assertEqual(got["c"], False)

    def test_base_exception_still_clears_busy_and_reports_done(self):
        w = self.worker()

        def flow(ui):
            raise SystemExit(3)
        self.assertEqual(self.run_flow(w, flow), 1)
        self.assertFalse(w.busy)
        self.assertEqual(self.run_flow(w, lambda ui: 0), 0)    # free again

    def test_shutdown_lets_go_of_the_window_while_the_flow_still_runs(self):
        """After shutdown the flow thread holds nothing of the window: not post, the prompter or on_done."""
        class Window:
            def __init__(self):
                self.prompter = Prompter()
                self.prompter.window = self            # the real prompter points back at its window
                self.posted = []

            def post(self, fn):
                self.posted.append(fn)

            def on_done(self, code):
                pass
        window = Window()
        gone = weakref.ref(window)
        w = Worker(window.post, window.prompter)
        gate, started = threading.Event(), threading.Event()

        def flow(ui):                                  # a long runner call: no question is waiting
            started.set()
            gate.wait(WAIT)
            ui.emit(Msg("check.ok", "ok"))
            return 0
        self.assertTrue(w.start(flow, window.on_done))
        self.assertTrue(started.wait(WAIT))
        w.shutdown(timeout=0.2)
        self.assertTrue(w.busy)                        # the flow is still running
        del window
        gc.collect()
        self.assertIsNone(gone())                      # nothing on the flow's side keeps the window alive
        gate.set()
        end = time.monotonic() + WAIT
        while w.busy and time.monotonic() < end:
            time.sleep(0.005)
        self.assertFalse(w.busy)
        self.assertIsInstance(w._prompter, gui_worker.Prompter)
        self.assertIs(w._prompter.confirm([PLAN]), False)
        self.assertIsNone(w._prompter.password())

    def test_ui_reads_the_prompter_under_the_lock(self):
        """Every WorkerUi method reads the worker's prompter holding the lock that shutdown() replaces it under."""
        reads = []

        class Owned:
            """A lock that knows which thread holds it."""

            def __init__(self):
                self._lock, self.owner = threading.Lock(), None

            def __enter__(self):
                self._lock.acquire()
                self.owner = threading.get_ident()
                return self

            def __exit__(self, *exc):
                self.owner = None
                self._lock.release()

        class Watched(Worker):
            @property
            def _prompter(self):
                reads.append(self._lock.owner == threading.get_ident())
                return self.__dict__["_watched"]

            @_prompter.setter
            def _prompter(self, value):
                self.__dict__["_watched"] = value
        self.prompter = Prompter(confirm=True, password=PW, fingerprints=True, download=True)
        w = Watched(self.post, self.prompter)
        w._lock = Owned()
        self.addCleanup(w.shutdown, 2.0)

        def flow(ui):
            ui.emit(Msg("check.ok", "ok"))
            ui.raw("bridge says hi")
            ui.loaded('load("x")')
            ui.confirm([PLAN])
            ui.get_password()
            ui.confirm_fingerprints(HOST, ["ssh-rsa SHA256:x"])
            ui.ask_download("abc123")
            return 0
        self.assertEqual(self.run_flow(w, flow), 0)
        self.assertEqual(len(reads), 7)
        self.assertEqual(reads, [True] * 7)
        self.assertEqual([k for k, _ in self.prompter.asked], ["confirm", "password", "fingerprints", "download"])

    def test_prompter_protocol(self):
        self.assertIsInstance(Prompter(), gui_worker.Prompter)
        for name in ("confirm", "password", "fingerprints", "download", "show", "show_raw", "loaded"):
            self.assertTrue(callable(getattr(gui_worker.Prompter, name)), name)


class ShutdownPasswordTests(Base):
    """Closing the window while the password is asked: the flow gets None and no holder keeps the password."""

    def record_requests(self):
        made = []

        class Recorded(gui_worker._Request):
            def __init__(self, default):
                super().__init__(default)
                made.append(self)
        patch = mock.patch.object(gui_worker, "_Request", Recorded)
        patch.start()
        self.addCleanup(patch.stop)
        return made

    def assert_nowhere(self, w, made):
        for req in made:
            self.assertIsNone(req.answer)
        for name, value in vars(w).items():
            if value is self.prompter:
                continue
            self.assertNotIn(PW, repr(getattr(value, "__dict__", value)), name)
        self.assertEqual(w._pending, [])

    def test_shutdown_while_password_pending_answers_none(self):
        made = self.record_requests()
        w = self.worker(Prompter(password=PW))
        got = {}

        def flow(ui):
            got["password"] = ui.get_password()
            return 0
        self.assertTrue(w.start(flow, self.done.append))
        end = time.monotonic() + WAIT
        while not self.posted and time.monotonic() < end:
            time.sleep(0.005)
        self.assertEqual(len(self.posted), 1)          # the password question waits; nobody pumps
        w.shutdown()
        self.assertEqual(got, {"password": None})
        self.pump(lambda: bool(self.done))             # the late question is skipped, on_done still arrives
        self.assertEqual(self.done, [0])
        self.assertEqual(self.prompter.asked, [])
        self.assertEqual(len(made), 1)
        self.assert_nowhere(w, made)

    def test_shutdown_from_inside_the_password_prompt_writes_nothing(self):
        made = self.record_requests()
        box = {}

        class ClosesWhileAsking(Prompter):
            def password(self):
                self.asked.append(("password", None))
                box["worker"].shutdown()               # the window closes while its question is open
                return PW                              # what had been typed comes back afterwards
        w = self.worker(ClosesWhileAsking())
        box["worker"] = w
        got = {}

        def flow(ui):
            got["password"] = ui.get_password()
            return 0
        self.assertTrue(w.start(flow, self.done.append))
        self.pump(lambda: bool(self.done))
        self.assertEqual(got, {"password": None})
        self.assertEqual([k for k, _ in self.prompter.asked], ["password"])
        self.assertEqual(len(made), 1)
        self.assert_nowhere(w, made)


class ConnectThroughWorkerTests(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"VBSETUP_LANG": "en"})
        env.start()
        self.addCleanup(env.stop)
        for patch in (mock.patch.object(S, "ssh_tools", return_value=("ssh", "ssh-keygen")),
                      mock.patch.object(prereq.shutil, "which", side_effect=lambda n: "/usr/bin/" + n),
                      mock.patch.object(envfile, "local_port_free", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_password_given_fingerprint_declined_uploads_nothing_and_leaks_nothing(self):
        d = self.home / ".ssh"
        d.mkdir()
        (d / "id_rsa").write_text("k", encoding="utf-8")
        (d / "id_rsa.pub").write_text(PUB + "\n", encoding="utf-8")
        runner = FakeRunner([
            (lambda a: "GlobalKnownHostsFile=none" in a, OK),
            (lambda a: a[0] == "ssh" and a[1:] == ["-V"], Result(0, "", "OpenSSH_9.0p1")),
            (lambda a: a[0] == "ssh" and "-G" in a, Result(0, "port 22\nuser alice", "")),
            (lambda a: a[0] == "ssh-keygen" and "-F" in a, Result(0, KH_OUT, "")),
            (lambda a: a[0] == "ssh-keygen", Result(0, PUB, "")),
            (lambda a: a[0] == "ssh" and "BatchMode=yes" in a, Result(255, "", "Permission denied")),
        ])
        prompter = Prompter(confirm=True, password=PW, fingerprints=False)
        w = self.worker(prompter)
        code = self.run_flow(w, lambda ui: flows.connect(runner, ui, HOST, 22, USER))
        self.assertEqual(code, 1)
        self.assertEqual([k for k, _ in prompter.asked], ["confirm", "password", "fingerprints"])
        self.assertFalse([c for c in runner.calls if "GlobalKnownHostsFile=none" in c[0]])
        self.assertEqual(prompter.shown[-1].code, "ssh.fingerprint_declined")
        for msg in prompter.shown:
            self.assertNotIn(PW, repr(msg))
        self.assertNotIn(PW, repr(prompter.raws) + repr(prompter.lines))
        self.assertNotIn(PW, self.log_text())
        for argv, _env, _input, _ns in runner.calls:
            self.assertFalse(any(PW in a for a in argv))
        self.assertEqual(set(prompter.threads), {self.main})


class NoTkinterTests(unittest.TestCase):
    def test_imports_with_tkinter_blocked(self):
        code = ("import sys\n"
                "sys.modules['tkinter'] = None\n"
                "sys.modules['_tkinter'] = None\n"
                "sys.path.insert(0, %r)\n"
                "import vbsetup.gui_worker\n"
                "print('ok')\n" % vbsetup_fakes.INSTALLER)
        res = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("ok", res.stdout)


if __name__ == "__main__":
    unittest.main()
