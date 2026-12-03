"""Runs a setup flow on a background thread and asks its questions on the window's main thread.

The flow sees a Ui (WorkerUi). Showing something is handed to the main thread through post(); a question is
posted the same way and the flow thread waits on an Event until the main thread has answered. Nothing here
touches tkinter: the window passes a post function (a polled queue) and a prompter that owns the dialogs.

The prompter (see Prompter) is only ever called inside a function given to post(), so it runs on the main
thread.
"""
from __future__ import annotations

import threading
from typing import Callable, List, Optional, Protocol, runtime_checkable

from vbsetup.core import logbook
from vbsetup.core.messages import Msg, VbError, render


@runtime_checkable
class Prompter(Protocol):
    """The window side of a Worker. Every method runs on the main thread, inside a function given to post().

    A question may be answered no (None for the password); the flow then stops. Nothing here keeps an answer.
    """

    def confirm(self, plan: List[Msg]) -> bool:
        """Show the plan messages and ask whether to go ahead; default no."""

    def password(self) -> Optional[str]:
        """The one-time SSH password, or None. Read it, clear where it was typed, keep no copy."""

    def fingerprints(self, lookup: str, fps: List[str]) -> bool:
        """Ask whether the recorded host-key fingerprints match; default no."""

    def download(self, commit: str) -> bool:
        """Ask whether to download the pinned bridge source; default no."""

    def show(self, msg: Msg) -> None:
        """Show one message (already logged by the worker)."""

    def show_raw(self, text: str) -> None:
        """Show bridge output as it came."""

    def loaded(self, line: str) -> None:
        """start printed this load(...) line."""


class _ClosedPrompter:
    """What the worker asks once the window is gone: every question is no (None for the password)."""

    def confirm(self, plan: List[Msg]) -> bool:
        return False

    def password(self) -> Optional[str]:
        return None

    def fingerprints(self, lookup: str, fps: List[str]) -> bool:
        return False

    def download(self, commit: str) -> bool:
        return False

    def show(self, msg: Msg) -> None:
        pass

    def show_raw(self, text: str) -> None:
        pass

    def loaded(self, line: str) -> None:
        pass


_CLOSED = _ClosedPrompter()


def _drop(_fn: Callable[[], None]) -> None:
    """The post function once the window is gone."""


class _Request:
    """One pending question. The answer lives here only until the asking thread has read it."""

    def __init__(self, default):
        self.event = threading.Event()
        self.default = default
        self.answer = default

    def release(self, answer) -> None:
        self.answer = answer
        self.event.set()


def _log(msg: Msg) -> None:
    logbook.append(render(msg, "en"), msg.level)


class WorkerUi:
    """The Ui a flow gets. Its methods run on the worker thread."""

    def __init__(self, worker: "Worker"):
        self._worker = worker

    def emit(self, msg: Msg) -> None:
        _log(msg)
        prompter = self._worker._current_prompter()
        self._worker._send(lambda: prompter.show(msg))

    def raw(self, text: str) -> None:
        prompter = self._worker._current_prompter()
        self._worker._send(lambda: prompter.show_raw(text))

    def loaded(self, line: str) -> None:
        _log(Msg("bridge.load_line", "ok", {"line": line}))
        prompter = self._worker._current_prompter()
        self._worker._send(lambda: prompter.loaded(line))

    def confirm(self, plan: List[Msg]) -> bool:
        plan = list(plan)
        for msg in plan:
            _log(msg)
        prompter = self._worker._current_prompter()
        return bool(self._worker._ask(lambda: prompter.confirm(plan), False))

    def get_password(self) -> Optional[str]:
        prompter = self._worker._current_prompter()
        return self._worker._ask(prompter.password, None)

    def confirm_fingerprints(self, lookup: str, fps: List[str]) -> bool:
        fps = list(fps)
        prompter = self._worker._current_prompter()
        return bool(self._worker._ask(lambda: prompter.fingerprints(lookup, fps), False))

    def ask_download(self, commit: str) -> bool:
        prompter = self._worker._current_prompter()
        return bool(self._worker._ask(lambda: prompter.download(commit), False))


class Worker:
    """One flow at a time on a daemon thread. Create it, start() flows, shutdown() when the window closes.

    post(fn) hands fn to the main thread, which runs it later. It must not block and must be safe to call from
    any thread (a queue the main thread polls). The prompter is a Prompter.

    The flow thread reaches the window only through post, the prompter and on_done, all kept on this object
    (never in the thread's arguments). shutdown() lets go of all three, so a flow that is still running then
    holds no window object: its Tk objects are never finalized on the flow thread.
    """

    def __init__(self, post: Callable[[Callable[[], None]], None], prompter: Prompter):
        self._post = post
        self._prompter = prompter
        self._on_done: Optional[Callable[[int], None]] = None
        self._lock = threading.Lock()
        self._closing = False
        self._thread: Optional[threading.Thread] = None
        self._pending: List[_Request] = []

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._thread is not None

    def start(self, fn: Callable[[WorkerUi], int], on_done: Callable[[int], None]) -> bool:
        with self._lock:
            if self._closing or self._thread is not None:
                return False
            thread = threading.Thread(target=self._run, args=(fn,), name="vbsetup-flow", daemon=True)
            self._thread, self._on_done = thread, on_done
        thread.start()
        return True

    def shutdown(self, timeout: float = 5.0) -> None:
        """Answer every waiting and later question no (None for the password), then wait for the thread.

        A flow that ends within timeout still has its on_done posted. Afterwards the worker lets go of post,
        the prompter and on_done: a flow that is still running reports nothing more.
        """
        with self._lock:
            self._closing = True
            waiting, self._pending = self._pending, []
            thread = self._thread
        for req in waiting:
            req.release(req.default)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        with self._lock:
            self._post, self._prompter, self._on_done = _drop, _CLOSED, None

    # --- worker thread ----------------------------------------------------------------------------------------

    def _current_prompter(self) -> Prompter:
        """The prompter, read under the lock that shutdown() replaces it under."""
        with self._lock:
            return self._prompter

    def _run(self, fn) -> None:
        code = 1
        try:
            ui = WorkerUi(self)
            try:
                code = fn(ui)
            except VbError as exc:
                ui.emit(exc.msg)
                code = 1
            except Exception as exc:
                ui.emit(Msg("cli.failed", "error", {"detail": str(exc) or type(exc).__name__}))
                code = 1
        finally:
            # Even a BaseException (SystemExit, ...) frees the worker and reports the end of the flow.
            result = code if isinstance(code, int) else 1
            with self._lock:
                self._thread = None
                on_done, self._on_done = self._on_done, None
            if on_done is not None:
                self._send(lambda: on_done(result), always=True)

    def _send(self, fn: Callable[[], None], always: bool = False) -> None:
        """Hand fn to the main thread; once shutdown has begun only on_done still goes (always)."""
        with self._lock:
            if self._closing and not always:
                return
            post = self._post
        try:
            post(fn)
        except Exception:
            pass

    def _ask(self, call: Callable[[], object], default):
        req = _Request(default)
        with self._lock:
            if self._closing:
                return default
            self._pending.append(req)
            post = self._post

        def on_main() -> None:
            with self._lock:
                skip = self._closing or req not in self._pending
            if skip:
                req.release(default)
                return
            try:
                answer = call()
            except Exception:
                answer = default
            with self._lock:
                # Closed (or answered by shutdown) while the question was open: the flow already has the
                # default, so a late answer such as a typed password is dropped, not written into the request.
                if self._closing or req.event.is_set():
                    return
                req.release(answer)

        try:
            post(on_main)
        except Exception:
            req.release(default)
        req.event.wait()
        answer, req.answer = req.answer, None
        with self._lock:
            if req in self._pending:
                self._pending.remove(req)
        return answer
