"""Shared helpers for the vbsetup tests (not a test module, so discovery skips it)."""
from __future__ import annotations

import contextlib
import os
import shutil
import sys
import tempfile
from typing import Callable, List, Tuple, Union

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.normpath(os.path.join(HERE, "..", "..", "installer"))


def add_installer_path():
    if INSTALLER not in sys.path:
        sys.path.insert(0, INSTALLER)


add_installer_path()

from vbsetup.core.runner import Result  # noqa: E402


class FakeRunner:
    """rules: [(predicate(argv) -> bool, Result | callable(argv) -> Result)]; first match wins."""

    def __init__(self, rules: List[Tuple[Callable, Union[Result, Callable]]]):
        self.rules = list(rules)
        self.calls = []

    def run(self, argv, *, timeout, env=None, input_text=None, new_session=False):
        self.calls.append((list(argv), env, input_text, new_session))
        for predicate, outcome in self.rules:
            if predicate(list(argv)):
                return outcome(list(argv)) if callable(outcome) else outcome
        raise AssertionError("no FakeRunner rule matches: %r" % (argv,))


class FakeUi:
    """A Ui for flow tests: records what a flow shows and asks, and answers from a script.

    Each question takes the next scripted answer of its kind; once the script runs out it answers no
    (False, or None for the password), the safe answer a closing window gives too.
    """

    def __init__(self, *, confirm=(), fingerprints=(), download=(), passwords=()):
        self.answers = {"confirm": list(confirm), "fingerprints": list(fingerprints),
                        "download": list(download), "password": list(passwords)}
        self.emitted = []   # Msg, in order
        self.raws = []      # bridge output, in order
        self.asked = []     # (kind, detail): ("confirm", [Msg]), ("password", None),
        #                     ("fingerprints", (lookup, [fp])), ("download", commit)
        self.lines = []     # load(...) lines handed to loaded()

    def _next(self, kind, default):
        queue = self.answers[kind]
        return queue.pop(0) if queue else default

    def codes(self):
        return [m.code for m in self.emitted]

    def kinds(self):
        return [kind for kind, _ in self.asked]

    def emit(self, msg):
        self.emitted.append(msg)

    def raw(self, text):
        self.raws.append(text)

    def confirm(self, plan):
        self.asked.append(("confirm", list(plan)))
        return self._next("confirm", False)

    def get_password(self):
        self.asked.append(("password", None))
        return self._next("password", None)

    def confirm_fingerprints(self, lookup, fps):
        self.asked.append(("fingerprints", (lookup, list(fps))))
        return self._next("fingerprints", False)

    def ask_download(self, commit):
        self.asked.append(("download", commit))
        return self._next("download", False)

    def loaded(self, line):
        self.lines.append(line)


@contextlib.contextmanager
def temp_home():
    """A throwaway home folder; HOME and USERPROFILE point at it until the block ends."""
    tmp = tempfile.mkdtemp(prefix="vbhome ")
    saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}
    os.environ["HOME"] = tmp
    os.environ["USERPROFILE"] = tmp
    try:
        yield tmp
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(tmp, ignore_errors=True)
