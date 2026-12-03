"""The setup flows that the command line and the window share.

A flow checks its inputs first (BadInput), lists what it will do, asks through the Ui, and only then
changes anything. It shows and asks only through the Ui and raises VbError for the front end to report.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Tuple

from vbsetup.core import bridge, envfile, paths, prereq, sshsetup
from vbsetup.core.messages import Msg, VbError

_HOST_RE = re.compile(r"\A(?:[A-Za-z0-9][A-Za-z0-9.:-]*|:[0-9A-Fa-f:]+)\Z")
_USER_RE = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")
_HEX64_RE = re.compile(r"\A[0-9A-Fa-f]{64}\Z")
_DEFAULT_WORDS = ("default", envfile.DEFAULT)
BRIDGE_COMMANDS = ("start", "stop", "status", "doctor", "eval")


class Ui(Protocol):
    """What a flow needs from its front end. Any question may be answered no; the flow then stops."""

    def emit(self, msg: Msg) -> None:
        """Show one message; the front end also logs it in English."""

    def raw(self, text: str) -> None:
        """Show bridge output as it came; never logged."""

    def confirm(self, plan: List[Msg]) -> bool:
        """Show the plan messages, then ask whether to go ahead. On no the flow reports cli.declined."""

    def get_password(self) -> Optional[str]:
        """The one-time SSH password, or None when there is none. Never stored or logged."""

    def confirm_fingerprints(self, lookup: str, fps: List[str]) -> bool:
        """Show the host-key fingerprints recorded for lookup and ask whether they match; default no."""

    def ask_download(self, commit: str) -> bool:
        """Ask whether to download the pinned bridge source; bridge.download_plan was emitted just before."""

    def loaded(self, line: str) -> None:
        """start printed this load(...) line: show it with the CIW hint. Copying it is up to the front end."""


class BadInput(VbError):
    """A value the person gave cannot be used. The command line reports it as a usage error (exit 2)."""


# --- input checks (before any question or side effect) -------------------------------------------------------

def check_target(host: Optional[str], user: Optional[str], port=22) -> None:
    """None skips a field that was not given; an empty string is checked (and refused)."""
    if host is not None and not _HOST_RE.match(host):
        raise BadInput("cli.bad_host", {"host": host})
    if user is not None and not _USER_RE.match(user):
        raise BadInput("cli.bad_user", {"user": user})
    try:
        number = int(port)
    except (TypeError, ValueError):
        raise BadInput("cli.bad_port")
    if not 1 <= number <= 65535:
        raise BadInput("cli.bad_port")


def check_name(value: Optional[str]) -> str:
    """A named connection: letters, digits and underscores, at most 24, and not 'default'."""
    try:
        envfile.validate_name(value or "")
    except VbError as exc:
        raise BadInput(exc.msg)
    return value or ""


def check_profile(value: Optional[str]) -> str:
    """A connection given by the person: None, 'default' or '(default)' mean the default connection."""
    if value is None or value.lower() in _DEFAULT_WORDS:
        return envfile.DEFAULT
    return check_name(value)


def check_deletable(value: Optional[str]) -> str:
    if (value or "").lower() in _DEFAULT_WORDS:
        raise BadInput("cli.default_not_deletable")
    return check_name(value)


def check_zip(zip_path, sha256: Optional[str]) -> Tuple[Optional[Path], str]:
    """A local bridge archive comes with the SHA-256 from a trusted source; returns (archive, hash)."""
    if bool(zip_path) != bool(sha256):
        raise BadInput("cli.zip_sha256_pair")
    sha = (sha256 or "").strip()
    if sha256 and not _HEX64_RE.match(sha):
        raise BadInput("cli.bad_sha256")
    archive = Path(os.path.abspath(os.path.expanduser(zip_path))) if zip_path else None
    if archive is not None and not archive.is_file():
        raise BadInput("cli.zip_missing", {"path": str(archive)})
    return archive, sha


# --- shared steps ---------------------------------------------------------------------------------------------

def _confirm(ui: Ui, plan: List[Msg]) -> bool:
    if ui.confirm(plan):
        return True
    ui.emit(Msg("cli.declined", "warn"))
    return False


def _shown(profile: str) -> str:
    return "default" if envfile.is_default(profile) else profile


def _load_env():
    path = paths.env_file()
    if not path.exists():
        raise VbError("env.missing", {"path": str(path)})
    text, env = envfile.load(path)
    return path, text, env


def _find_profile(env: dict, name: str) -> Optional[str]:
    for found in envfile.discover_profiles(env)[1:]:
        if found.lower() == name.lower():
            return found
    return None


def _existing(env: dict, profile: str) -> str:
    if envfile.is_default(profile):
        return profile
    found = _find_profile(env, profile)
    if found is None:
        raise VbError("profile.unknown", {"name": profile})
    return found


def _stored(profile: str) -> str:
    """A named connection as spelled in .env (matched without regard to case); unknown names stop here."""
    if envfile.is_default(profile):
        return profile
    _, _, env = _load_env()
    return _existing(env, profile)


def _fields(env: dict, profile: str) -> Dict[str, str]:
    sfx = envfile.suffix(profile)

    def get(key: str) -> str:
        return envfile.get_ci(env, key + sfx).strip()
    return {"host": get("VB_REMOTE_HOST"), "user": get("VB_REMOTE_USER"),
            "remote": get("VB_REMOTE_PORT"), "local": get("VB_LOCAL_PORT")}


def _conn(env: dict, profile: str) -> dict:
    row = _fields(env, profile)
    return {"name": _shown(profile), "host": row["host"], "user": row["user"],
            "remote": row["remote"] or "-", "local": row["local"] or "-"}


def _defaults(env: dict) -> Tuple[str, List[Tuple[str, bool]]]:
    """(VB_PROFILE as written, [(profile, is the .env default)]) with the default connection first."""
    chosen = envfile.get_ci(env, "VB_PROFILE").strip().strip("'\"")
    rows = []
    for profile in envfile.discover_profiles(env):
        rows.append((profile, profile.lower() == chosen.lower() if chosen else envfile.is_default(profile)))
    return chosen, rows


def _save_env(ui: Ui, path: Path, before: str, after: str) -> None:
    backup = envfile.save(path, before, after)
    if backup is not None:
        ui.emit(Msg("env.backup", "info", {"backup": str(backup)}))


def _prereq(runner, ui: Ui, need_gui: bool, nt: Optional[bool]) -> bool:
    ok, msgs = prereq.check(runner, need_gui=need_gui, nt=nt)
    for msg in msgs:
        ui.emit(msg)
    ui.emit(Msg("check.ok", "ok") if ok else Msg("check.failed", "error"))
    return ok


def _client_exe(nt: Optional[bool]) -> Path:
    return paths.bridge_exe(bridge.bridge_dir(bridge.resolve_toolkit(None)), nt)


def _ready(ui: Ui, nt: Optional[bool]) -> Optional[Path]:
    exe = _client_exe(nt)
    if not exe.exists():
        ui.emit(Msg("bridge.not_installed", "error", {"path": str(exe)}))
        return None
    _load_env()
    return exe


def _run_bridge(runner, ui: Ui, exe: Path, args: List[str], profile: str, timeout: float):
    res = bridge.run_for_profile(runner, exe, args, profile, paths.env_file(), timeout)
    ui.raw(res.out)
    ui.raw(res.err)
    return res


def _failed(ui: Ui, command: str, res) -> int:
    ui.emit(Msg("bridge.command_failed", "error", {"command": command, "code": res.code}))
    return 1


# --- check / connect ------------------------------------------------------------------------------------------

def check(runner, ui: Ui, *, need_gui: bool = False, nt: Optional[bool] = None) -> int:
    return 0 if _prereq(runner, ui, need_gui, nt) else 1


def connect(runner, ui: Ui, host: str, port, user: str) -> int:
    """Passwordless SSH: plan and consent, key and ~/.ssh/config, then the password upload if still needed."""
    check_target(host or "", user or "", port)
    port = int(port)

    def consent(plan) -> bool:
        key = "connect.plan_key_reuse" if plan.key_exists else "connect.plan_key_new"
        return _confirm(ui, [
            Msg("connect.plan", "info", {"user": plan.user, "host": plan.host, "port": plan.port}),
            Msg(key, "info", {"key": str(plan.key.priv)}),
            Msg("connect.plan_config" if plan.config_changes else "connect.plan_config_same", "info"),
            Msg("connect.plan_remote", "info", {"host": plan.host}),
        ])

    ok = sshsetup.connect(runner, host, port, user, consent=consent,
                          confirm_fingerprints=ui.confirm_fingerprints, get_password=ui.get_password,
                          emit=ui.emit)
    return 0 if ok else 1


# --- install-bridge -------------------------------------------------------------------------------------------

def _install_client(runner, ui: Ui, toolkit: Path, bdir: Path, has_source: bool, zip_path: Optional[Path],
                    sha: str, nt: Optional[bool]) -> None:
    if has_source:
        ui.emit(Msg("bridge.source_present", "info", {"path": str(bdir)}))
    else:
        if zip_path is not None:
            backup = bridge.install_source(toolkit, local_zip=zip_path, expected_sha256=sha)
        else:
            backup = bridge.install_source(toolkit)
        ui.emit(Msg("bridge.source_installed", "ok", {"path": str(bdir)}))
        if backup is not None:
            ui.emit(Msg("bridge.source_backup", "info", {"backup": str(backup)}))
    had_venv = paths.venv_python(bdir, nt).exists()
    moved = bridge.ensure_venv(runner, bdir, nt=nt)
    if moved:
        ui.emit(Msg("bridge.venv_rebuilt", "warn", {"backup": moved}))
    elif not had_venv:
        ui.emit(Msg("bridge.venv_created", "ok", {"path": str(bdir / ".venv")}))
    if bridge.ensure_package(runner, bdir, nt=nt):
        ui.emit(Msg("bridge.package_installed", "ok"))


def install_bridge(runner, ui: Ui, *, host: Optional[str] = None, user: Optional[str] = None,
                   profile: Optional[str] = None, toolkit: Optional[str] = None, zip_path=None,
                   sha256: Optional[str] = None, nt: Optional[bool] = None) -> int:
    """Bridge client and .env: checks the inputs and the toolkit folder, asks every question, then installs."""
    profile = check_profile(profile)
    check_target(host, user)
    archive, sha = check_zip(zip_path, sha256)
    env_path = paths.env_file()
    env_absent = not env_path.exists()
    update = None
    if env_absent:
        if not envfile.is_default(profile):
            raise BadInput("cli.env_missing_named", {"name": profile})
        if not (host and user):
            raise BadInput("cli.need_host_user")
    else:
        _, env = envfile.load(env_path)
        profile = _existing(env, profile)
        cur = _conn(env, profile)
        new_host, new_user = host or cur["host"], user or cur["user"]
        if (new_host, new_user) != (cur["host"], cur["user"]):
            if not (new_host and new_user):
                raise BadInput("cli.need_host_user")
            update = (cur, new_host, new_user)
    kit_dir = bridge.resolve_toolkit(os.path.abspath(os.path.expanduser(toolkit)) if toolkit else None)
    bridge.check_location(kit_dir)
    bdir = bridge.bridge_dir(kit_dir)
    has_source = (bdir / "pyproject.toml").is_file()

    if not has_source and archive is None:
        ui.emit(Msg("bridge.download_plan", "info", {"path": str(bdir), "commit": bridge.BRIDGE_COMMIT}))
        if not ui.ask_download(bridge.BRIDGE_COMMIT):
            ui.emit(Msg("cli.declined", "warn"))
            return 1
    if env_absent:
        if not _confirm(ui, [Msg("env.create_plan", "info", {"path": str(env_path), "user": user, "host": host})]):
            return 1
    if update is not None:
        cur, new_host, new_user = update
        plan = Msg("env.update_plan", "info", {"name": cur["name"], "old": "%s@%s" % (cur["user"], cur["host"]),
                                               "new": "%s@%s" % (new_user, new_host)})
        if not _confirm(ui, [plan]):
            return 1

    _install_client(runner, ui, kit_dir, bdir, has_source, archive, sha, nt)
    exe = paths.bridge_exe(bdir, nt)
    if env_absent:
        bridge.init_env(runner, exe, host, user)
        ui.emit(Msg("env.created", "ok", {"path": str(env_path)}))
    elif update is not None:
        _, new_host, new_user = update
        before, _ = envfile.load(env_path)
        _save_env(ui, env_path, before, envfile.update_connection_text(before, profile, new_host, new_user))
        ui.emit(Msg("env.updated", "ok", {"name": _shown(profile), "user": new_user, "host": new_host}))
    else:
        ui.emit(Msg("env.kept", "info", {"path": str(env_path)}))
    bridge.save_toolkit_record(kit_dir, exe)
    ui.emit(Msg("bridge.install_done", "ok"))
    return 0


# --- profiles -------------------------------------------------------------------------------------------------

def profiles_overview() -> List[dict]:
    """Every connection in .env, the default connection first, for a picker; [] when there is no .env."""
    path = paths.env_file()
    if not path.exists():
        return []
    _, env = envfile.load(path)
    rows = []
    for profile, is_default in _defaults(env)[1]:
        f = _fields(env, profile)
        rows.append({"name": _shown(profile), "host": f["host"], "user": f["user"], "remote_port": f["remote"],
                     "local_port": f["local"], "is_default": is_default})
    return rows


def profile_list(ui: Ui) -> int:
    _, _, env = _load_env()
    chosen, rows = _defaults(env)
    for profile, is_default in rows:
        row = _conn(env, profile)
        row.update(marker="*" if is_default else " ", user=row["user"] or "?", host=row["host"] or "?")
        ui.emit(Msg("profile.row", "info", row))
    if not any(is_default for _, is_default in rows):
        ui.emit(Msg("profile.default_missing", "warn", {"name": chosen}))
    ui.emit(Msg("profile.legend"))
    return 0


def profile_add(ui: Ui, name: str, host: str, user: str) -> int:
    name = check_name(name)
    check_target(host or "", user or "")
    path, _, env = _load_env()
    if _find_profile(env, name) is not None:
        raise VbError("profile.exists", {"name": name})
    remote, local = envfile.pick_port_pair(env, user, name, envfile.local_port_free)
    if not _confirm(ui, [Msg("profile.add_plan", "info", {"name": name, "user": user, "host": host,
                                                          "remote": remote, "local": local, "path": str(path)})]):
        return 1
    before, _ = envfile.load(path)
    _save_env(ui, path, before, envfile.add_profile_text(before, name, host, user, remote, local))
    ui.emit(Msg("profile.added", "ok", {"name": name}))
    return 0


def profile_delete(runner, ui: Ui, name: str, nt: Optional[bool] = None) -> int:
    """Stops the connection's tunnel first (when the client is installed), then removes it from .env."""
    name = check_deletable(name)
    path, _, env = _load_env()
    name = _existing(env, name)
    if not _confirm(ui, [Msg("profile.delete_plan", "warn", {"name": name})]):
        return 1
    exe = _client_exe(nt)
    if exe.exists() and _run_bridge(runner, ui, exe, ["stop"], name, 15).code != 0:
        raise VbError("profile.stop_failed", {"name": name})
    before, _ = envfile.load(path)
    _save_env(ui, path, before, envfile.remove_profile_text(before, name))
    ui.emit(Msg("profile.deleted", "ok", {"name": name}))
    return 0


def profile_default(ui: Ui, name: Optional[str]) -> int:
    profile = check_profile(name)
    path, _, env = _load_env()
    profile = _existing(env, profile)
    if not _confirm(ui, [Msg("profile.default_plan", "warn", {"name": _shown(profile)})]):
        return 1
    before, _ = envfile.load(path)
    _save_env(ui, path, before, envfile.set_default_text(before, profile))
    ui.emit(Msg("profile.default_set", "ok", {"name": _shown(profile)}))
    return 0


# --- bridge commands ------------------------------------------------------------------------------------------

def _start(runner, ui: Ui, profile: str, nt: Optional[bool]) -> int:
    exe = _ready(ui, nt)
    if exe is None:
        return 1
    res = _run_bridge(runner, ui, exe, ["start"], profile, 90)
    if res.code != 0:
        ui.emit(Msg("bridge.start_failed", "error", {"code": res.code}))
        return 1
    line = bridge.parse_load_line(res.out)
    if line is None:
        ui.emit(Msg("bridge.no_load_line", "warn"))
        return 0
    ui.loaded(line)
    return 0


def _stop(runner, ui: Ui, profile: str, nt: Optional[bool]) -> int:
    exe = _ready(ui, nt)
    if exe is None:
        return 1
    res = _run_bridge(runner, ui, exe, ["stop"], profile, 30)
    if res.code != 0:
        return _failed(ui, "stop", res)
    ui.emit(Msg("bridge.stopped", "ok"))
    return 0


def _status(runner, ui: Ui, profile: str, nt: Optional[bool]) -> int:
    exe = _client_exe(nt)
    if exe.exists():
        ui.emit(Msg("status.client", "info", {"path": str(exe)}))
    else:
        ui.emit(Msg("bridge.not_installed", "error", {"path": str(exe)}))
    _, _, env = _load_env()
    row = _conn(env, profile)
    if row["host"] and row["user"]:
        ui.emit(Msg("status.connection", "info", row))
    else:
        ui.emit(Msg("status.no_connection", "warn", {"name": row["name"]}))
    if not exe.exists():
        return 1
    res = _run_bridge(runner, ui, exe, ["status"], profile, 30)
    if res.code != 0:
        return _failed(ui, "status", res)
    ui.emit(Msg("bridge.connected", "ok") if bridge.daemon_ok(res.out) else Msg("bridge.not_connected", "warn"))
    return 0


def _doctor(runner, ui: Ui, profile: str, nt: Optional[bool]) -> int:
    ok = _prereq(runner, ui, False, nt)
    exe = _ready(ui, nt)
    if exe is None:
        return 1
    res = _run_bridge(runner, ui, exe, ["doctor"], profile, 45)
    if res.code != 0:
        return _failed(ui, "doctor", res)
    return 0 if ok else 1


def _eval(runner, ui: Ui, profile: str, expr: str, nt: Optional[bool]) -> int:
    exe = _ready(ui, nt)
    if exe is None:
        return 1
    res = _run_bridge(runner, ui, exe, ["eval", expr], profile, 20)
    return _failed(ui, "eval", res) if res.code != 0 else 0


def bridge_cmd(runner, ui: Ui, cmd: str, profile: Optional[str] = None, *, expr: Optional[str] = None,
               nt: Optional[bool] = None) -> int:
    """start, stop, status, doctor or eval for one connection. The default connection is confirmed first."""
    if cmd not in BRIDGE_COMMANDS:
        raise ValueError("unknown bridge command: %r" % (cmd,))
    if cmd == "eval" and expr is None:
        raise ValueError("eval needs an expression")
    profile = _stored(check_profile(profile))
    if cmd == "eval":
        return _eval(runner, ui, profile, expr, nt)
    return {"start": _start, "stop": _stop, "status": _status, "doctor": _doctor}[cmd](runner, ui, profile, nt)
