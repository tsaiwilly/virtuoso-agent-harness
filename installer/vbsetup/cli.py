"""vbsetup command line: argument parsing, usage checks (exit 2) and the terminal side of the shared flows.

The setup steps themselves are in vbsetup.flows, which the window uses too; every sentence comes from
the message catalogs.
"""
from __future__ import annotations

import argparse
import contextlib
import getpass
import importlib
import io
import os
import subprocess
import sys
from typing import List, Optional

from vbsetup import __version__, flows
from vbsetup.core import kit, logbook, prereq
from vbsetup.core.messages import LANGS, Msg, VbError, detect_lang, render, save_lang
from vbsetup.core.runner import Runner

_LINUX_CLIPBOARD = ("wl-copy", "xclip -selection clipboard", "xsel --clipboard --input")


class Ctx:
    """What every handler shares: the runner, the streams, the platform seam and the language."""

    def __init__(self, runner, stdin, stdout, nt: bool):
        self.runner, self.stdin, self.stdout, self.nt = runner, stdin, stdout, nt
        self.lang = detect_lang()

    def write(self, text: str) -> None:
        try:
            self.stdout.write(text)
        except UnicodeEncodeError:
            enc = getattr(self.stdout, "encoding", None) or "ascii"
            self.stdout.write(text.encode(enc, "replace").decode(enc))
        self.stdout.flush()

    def raw(self, text: str) -> None:
        """Bridge CLI output: printed as it came, never logged."""
        if text:
            self.write(text + "\n")

    def emit(self, msg: Msg) -> None:
        self.write(render(msg, self.lang) + "\n")
        logbook.append(render(msg, "en"), msg.level)

    def ask(self, msg: Msg) -> bool:
        """Read one line; only y or yes means yes. End of input, Ctrl-C or anything else is no."""
        self.write(render(msg, self.lang) + " [y/N] ")
        logbook.append(render(msg, "en") + " [y/N]", msg.level)
        try:
            line = self.stdin.readline()
        except (EOFError, KeyboardInterrupt, OSError, ValueError):
            line = ""
        if not line.endswith("\n"):
            self.write("\n")
        return line.strip().lower() in ("y", "yes")


# --- the terminal Ui ------------------------------------------------------------------------------------------

def _isatty(stream) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError, ValueError):
        return False


def _read_secret_line(stream) -> str:
    try:
        line = stream.readline()
    except (EOFError, KeyboardInterrupt, OSError, ValueError):
        return ""
    if line.endswith("\n"):
        line = line[:-1]
    if line.endswith("\r"):
        line = line[:-1]
    return line


def _fingerprint_matches(wanted: str, listed: str) -> bool:
    """Exact match with the listed entry ("ssh-rsa SHA256:...") or with its SHA256:... part alone."""
    parts = listed.split()
    return wanted == listed or (bool(parts) and wanted == parts[-1])


def _clipboard_commands(nt: bool) -> List[List[str]]:
    if nt:
        return [["clip"]]
    if sys.platform == "darwin":
        return [["pbcopy"]]
    # These tools keep serving the selection from a background child; detach its output so the pipe closes.
    return [["sh", "-c", "exec %s >/dev/null 2>&1" % tool] for tool in _LINUX_CLIPBOARD]


def _copy(ctx: Ctx, text: str) -> None:
    for argv in _clipboard_commands(ctx.nt):
        try:
            if ctx.runner.run(argv, timeout=10, input_text=text).code == 0:
                ctx.emit(Msg("bridge.copied", "ok"))
                return
        except VbError:
            continue
    ctx.emit(Msg("bridge.copy_unavailable", "warn"))


class CliUi:
    """flows.Ui on a terminal: --yes, --trust-fingerprint, --password-stdin, --copy and the terminal checks."""

    def __init__(self, ctx: Ctx, a):
        self.ctx = ctx
        self.yes = bool(getattr(a, "yes", False))
        self.trust = (getattr(a, "trust_fingerprint", None) or "").strip()
        self.password_stdin = bool(getattr(a, "password_stdin", False))
        self.copy = bool(getattr(a, "copy", False))
        self.host = getattr(a, "host", None) or ""
        self.user = getattr(a, "user", None) or ""
        self._password: Optional[str] = None
        if self.password_stdin:
            # Read first so that later [y/N] answers can follow on the same input; a terminal gets no echo.
            self._password = self._getpass() if _isatty(ctx.stdin) else _read_secret_line(ctx.stdin)

    def emit(self, msg: Msg) -> None:
        self.ctx.emit(msg)

    def raw(self, text: str) -> None:
        self.ctx.raw(text)

    def _go_ahead(self) -> bool:
        return self.yes or self.ctx.ask(Msg("cli.proceed"))

    def confirm(self, plan: List[Msg]) -> bool:
        for msg in plan:
            self.ctx.emit(msg)
        return self._go_ahead()

    def ask_download(self, commit: str) -> bool:
        return self._go_ahead()

    def _getpass(self) -> Optional[str]:
        prompt = render(Msg("connect.password_prompt", "info", {"user": self.user, "host": self.host}),
                        self.ctx.lang)
        try:
            return getpass.getpass(prompt) or None
        except (EOFError, KeyboardInterrupt):
            return None

    def get_password(self) -> Optional[str]:
        if self.password_stdin:
            password, self._password = self._password, None
            return password or None
        return self._getpass() if _isatty(self.ctx.stdin) else None

    def confirm_fingerprints(self, lookup: str, fps: List[str]) -> bool:
        """--trust-fingerprint decides alone; without it only a terminal may answer the question."""
        wanted = self.trust
        if wanted:
            if any(_fingerprint_matches(wanted, fp) for fp in fps):
                return True
            self.emit(Msg("connect.fp_mismatch", "warn"))
        self.emit(Msg("connect.fp_list", "info", {"lookup": lookup}))
        for fp in fps:
            self.emit(Msg("connect.fp_item", "info", {"fp": fp}))
        if wanted:
            return False
        if not _isatty(self.ctx.stdin):
            self.emit(Msg("ssh.fingerprint_needs_flag", "warn"))
            return False
        return self.ctx.ask(Msg("connect.fp_confirm", "warn"))

    def loaded(self, line: str) -> None:
        self.emit(Msg("bridge.load_line", "ok", {"line": line}))
        self.emit(Msg("bridge.switch_hint"))
        if self.copy:
            _copy(self.ctx, line)


# --- flow commands: usage checks first (flows.BadInput is exit 2), then the shared flow -----------------------

def cmd_check(ctx: Ctx, a) -> int:
    return flows.check(ctx.runner, CliUi(ctx, a), nt=ctx.nt)


def cmd_connect(ctx: Ctx, a) -> int:
    flows.check_target(a.host, a.user, a.port)
    ui = CliUi(ctx, a)          # reads the --password-stdin line now, before any question
    return flows.connect(ctx.runner, ui, a.host, a.port, a.user)


def cmd_install_bridge(ctx: Ctx, a) -> int:
    flows.check_profile(a.profile)
    flows.check_target(a.host, a.user)
    flows.check_zip(a.zip, a.sha256)
    return flows.install_bridge(ctx.runner, CliUi(ctx, a), host=a.host, user=a.user, profile=a.profile,
                                toolkit=a.toolkit, zip_path=a.zip, sha256=a.sha256, nt=ctx.nt)


def cmd_profile_list(ctx: Ctx, a) -> int:
    return flows.profile_list(CliUi(ctx, a))


def cmd_profile_add(ctx: Ctx, a) -> int:
    flows.check_name(a.name)
    flows.check_target(a.host, a.user)
    return flows.profile_add(CliUi(ctx, a), a.name, a.host, a.user)


def cmd_profile_delete(ctx: Ctx, a) -> int:
    flows.check_deletable(a.name)
    return flows.profile_delete(ctx.runner, CliUi(ctx, a), a.name, nt=ctx.nt)


def cmd_profile_default(ctx: Ctx, a) -> int:
    flows.check_profile(a.name)
    return flows.profile_default(CliUi(ctx, a), a.name)


def cmd_bridge(ctx: Ctx, a) -> int:
    flows.check_profile(a.profile)
    return flows.bridge_cmd(ctx.runner, CliUi(ctx, a), a.bridge_command, a.profile,
                            expr=getattr(a, "expr", None), nt=ctx.nt)


# --- the window -----------------------------------------------------------------------------------------------

def _no_window(ctx: Ctx) -> int:
    """No tkinter here: what is missing, how to install it, and that the command line does the same."""
    missing = Msg("prereq.missing", "error", {"item": "tkinter"})
    _ok, msgs = prereq.check(ctx.runner, need_gui=True, nt=ctx.nt)
    if missing not in msgs:            # a fresh interpreter may load it although this one cannot
        msgs.insert(0, missing)
    for msg in msgs:
        ctx.emit(msg)
    ctx.emit(Msg("gui.use_cli", "info"))
    return 1


def cmd_gui(ctx: Ctx, a) -> int:
    try:
        gui = importlib.import_module("vbsetup.gui")      # loads tkinter; nothing else in the CLI needs it
    except ImportError as exc:
        if (exc.name or "").lstrip("_").split(".")[0] != "tkinter":
            raise
        return _no_window(ctx)
    return gui.run(runner=ctx.runner, lang=ctx.lang)


# --- pass-through commands and lang ---------------------------------------------------------------------------

def _exit_code(exc: SystemExit) -> int:
    if exc.code is None:
        return 0
    return exc.code if isinstance(exc.code, int) else 1


@contextlib.contextmanager
def _stdin_as(stream):
    saved = sys.stdin
    sys.stdin = stream
    try:
        yield
    finally:
        sys.stdin = saved


def _kit_main(ctx: Ctx, sub: str, rest: List[str]) -> int:
    module = kit.install_skills_module()
    with contextlib.redirect_stdout(ctx.stdout), contextlib.redirect_stderr(ctx.stdout), _stdin_as(ctx.stdin):
        try:
            return int(module.main([sub, *rest]) or 0)
        except SystemExit as exc:
            return _exit_code(exc)


def cmd_install_skills(ctx: Ctx, rest: List[str]) -> int:
    return _kit_main(ctx, "skills", rest)


def cmd_rules(ctx: Ctx, rest: List[str]) -> int:
    return _kit_main(ctx, "rules", rest)


def cmd_vnc(ctx: Ctx, rest: List[str]) -> int:
    return 0 if subprocess.call([sys.executable, str(kit.vnc_script()), *rest]) == 0 else 1


def cmd_lang(ctx: Ctx, a) -> int:
    if a.lang is None:
        ctx.emit(Msg("lang.current", "info", {"lang": ctx.lang}))
        return 0
    save_lang(a.lang)
    ctx.lang = a.lang
    ctx.emit(Msg("lang.saved", "ok", {"lang": a.lang}))
    effective = detect_lang()
    if effective != a.lang:
        ctx.emit(Msg("lang.overridden", "warn", {"lang": effective}))
    return 0


PASSTHROUGH = {"install-skills": cmd_install_skills, "rules": cmd_rules, "vnc": cmd_vnc}


# --- parser and entry point -----------------------------------------------------------------------------------

def build_parser(lang: str) -> argparse.ArgumentParser:
    def h(code: str) -> str:
        return render(Msg(code), lang)

    parser = argparse.ArgumentParser(prog="python3 installer", description=h("help.vbsetup"))
    parser.add_argument("--version", action="version", version="vbsetup " + __version__)
    sub = parser.add_subparsers(dest="command", metavar="command")

    def command(owner, name: str, handler, help_code: str):
        p = owner.add_parser(name, help=h(help_code), description=h(help_code))
        p.set_defaults(handler=handler)
        return p

    def yes(p) -> None:
        p.add_argument("--yes", action="store_true", help=h("help.yes"))

    command(sub, "check", cmd_check, "help.check")
    p = command(sub, "connect", cmd_connect, "help.connect")
    p.add_argument("--host", required=True)
    p.add_argument("--user", required=True)
    p.add_argument("--port", type=int, default=22)
    p.add_argument("--password-stdin", action="store_true", help=h("help.password_stdin"))
    p.add_argument("--trust-fingerprint", metavar="FP", help=h("help.trust_fingerprint"))
    yes(p)
    p = command(sub, "install-bridge", cmd_install_bridge, "help.install_bridge")
    p.add_argument("--host")
    p.add_argument("--user")
    p.add_argument("-p", "--profile", metavar="NAME", help=h("help.profile_opt"))
    p.add_argument("--toolkit", metavar="DIR", help=h("help.toolkit"))
    p.add_argument("--zip", metavar="FILE", help=h("help.zip"))
    p.add_argument("--sha256", metavar="HEX")
    yes(p)

    prof = sub.add_parser("profile", help=h("help.profile"), description=h("help.profile"))
    actions = prof.add_subparsers(dest="action", metavar="action", required=True)
    command(actions, "list", cmd_profile_list, "help.profile_list")
    p = command(actions, "add", cmd_profile_add, "help.profile_add")
    p.add_argument("name", metavar="NAME")
    p.add_argument("--host", required=True)
    p.add_argument("--user", required=True)
    yes(p)
    p = command(actions, "delete", cmd_profile_delete, "help.profile_delete")
    p.add_argument("name", metavar="NAME")
    yes(p)
    p = command(actions, "default", cmd_profile_default, "help.profile_default")
    p.add_argument("name", metavar="NAME|default")
    yes(p)

    for name in flows.BRIDGE_COMMANDS:
        p = command(sub, name, cmd_bridge, "help." + name)
        p.set_defaults(bridge_command=name)
        if name == "eval":
            p.add_argument("expr", metavar="EXPR")
        p.add_argument("-p", "--profile", metavar="NAME", help=h("help.profile_opt"))
        if name == "start":
            p.add_argument("--copy", action="store_true", help=h("help.copy"))
    for name in PASSTHROUGH:
        code = "help." + name.replace("-", "_")
        sub.add_parser(name, help=h(code), description=h(code), add_help=False)
    command(sub, "gui", cmd_gui, "help.gui")
    p = command(sub, "lang", cmd_lang, "help.lang")
    p.add_argument("lang", nargs="?", choices=LANGS)
    return parser


def _run(ctx: Ctx, handler, args) -> int:
    try:
        return handler(ctx, args)
    except flows.BadInput as exc:
        ctx.emit(exc.msg)
        return 2
    except VbError as exc:
        ctx.emit(exc.msg)
        return 1
    except OSError as exc:
        ctx.emit(Msg("cli.failed", "error", {"detail": str(exc) or type(exc).__name__}))
        return 1
    except KeyboardInterrupt:
        ctx.emit(Msg("cli.interrupted", "warn"))
        return 1


def main(argv: Optional[List[str]] = None, *, runner=None, stdin=None, stdout=None,
         nt: Optional[bool] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if stdin is None:
        stdin = sys.stdin if sys.stdin is not None else io.StringIO()
    ctx = Ctx(runner if runner is not None else Runner(), stdin, stdout if stdout is not None else sys.stdout,
              os.name == "nt" if nt is None else bool(nt))
    if argv and argv[0] in PASSTHROUGH:
        return _run(ctx, PASSTHROUGH[argv[0]], argv[1:])
    parser = build_parser(ctx.lang)
    with contextlib.redirect_stdout(ctx.stdout), contextlib.redirect_stderr(ctx.stdout):
        try:
            args = parser.parse_args(argv)
        except SystemExit as exc:
            return _exit_code(exc)
        if not args.command:
            parser.print_help()
            return 2
    return _run(ctx, args.handler, args)
