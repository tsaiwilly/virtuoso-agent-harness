"""The shared ~/.virtuoso-bridge/.env: text-level edits that keep everything else in the file intact.

The same file is read and written by the Windows console, so the line format, profile rules and
the port-pair algorithm here must stay identical to it.
"""
from __future__ import annotations

import hashlib
import re
import socket
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from vbsetup.core import paths
from vbsetup.core.fsutil import write_atomic_with_backup
from vbsetup.core.messages import Msg, VbError

DEFAULT = "(default)"
MANAGED_KEYS = ("VB_REMOTE_HOST", "VB_REMOTE_USER", "VB_REMOTE_PORT", "VB_LOCAL_PORT")

_NAME_RE = re.compile(r"[A-Za-z0-9_]{1,24}")


def read_env_text(text: str) -> Dict[str, str]:
    env: Dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        eq = line.find("=")
        if eq <= 0:
            continue
        key = line[:eq].strip()
        if not key:
            continue
        env[key] = line[eq + 1:].strip()
    return env


def get_ci(env: Dict[str, str], key: str, default: str = "") -> str:
    wanted = key.lower()
    for k, v in env.items():
        if k.lower() == wanted:
            return v
    return default


def is_default(profile: Optional[str]) -> bool:
    return profile is None or profile == "" or profile == DEFAULT


def suffix(profile: Optional[str]) -> str:
    return "" if is_default(profile) else "_" + str(profile)


def _valid_name(name: str) -> bool:
    return bool(_NAME_RE.fullmatch(name)) and name.lower() != "default"


def validate_name(name: str) -> None:
    if not _valid_name(name):
        raise VbError(Msg("profile.bad_name", "error", {"name": name}))


def discover_profiles(env: Dict[str, str]) -> List[str]:
    found: Dict[str, str] = {}
    for key, value in env.items():
        if not value.strip():
            continue
        upper = key.upper()
        for managed in MANAGED_KEYS:
            prefix = managed + "_"
            if upper.startswith(prefix):
                name = key[len(prefix):]
                if _valid_name(name):
                    found.setdefault(name.lower(), name)
                break
    return [DEFAULT] + [found[k] for k in sorted(found)]


def _key_regex(key: str) -> str:
    return r"^[ \t]*(?:export[ \t]+)?" + re.escape(key) + r"[ \t]*="


def update_env_key(text: str, key: str, value: Optional[str]) -> str:
    if value is None:
        return re.sub(r"(?im)" + _key_regex(key) + r"[^\r\n]*(?:\r?\n|$)", lambda m: "", text)
    rx = re.compile(r"(?im)" + _key_regex(key) + r"[^\r\n]*")
    line = "%s=%s" % (key, value)
    if rx.search(text):
        return rx.sub(lambda m: line, text)
    nl = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith("\n"):
        text += nl
    return text + line + nl


def update_connection_text(text: str, profile: Optional[str], host: str, user: str) -> str:
    sfx = suffix(profile)
    text = update_env_key(text, "VB_REMOTE_HOST" + sfx, host)
    return update_env_key(text, "VB_REMOTE_USER" + sfx, user)


def add_profile_text(text: str, name: str, host: str, user: str, remote_port: int, local_port: int) -> str:
    return text + (
        "\n# profile: {n}\nVB_REMOTE_HOST_{n}={h}\nVB_REMOTE_USER_{n}={u}\n"
        "VB_REMOTE_PORT_{n}={rp}\nVB_LOCAL_PORT_{n}={lp}\n"
    ).format(n=name, h=host, u=user, rp=remote_port, lp=local_port)


def remove_profile_text(text: str, name: str) -> str:
    esc = re.escape(name)
    for key in MANAGED_KEYS:
        text = update_env_key(text, key + "_" + name, None)
    # The blank line that add_profile_text put in front of its marker goes with it.
    text = re.sub(
        r"(?im)(?:^[ \t]*\r?\n)?^[ \t]*#[ \t]*profile:[ \t]*" + esc + r"[ \t]*(?:\r?\n|$)",
        lambda m: "", text)
    text = re.sub(
        r"(?im)^[ \t]*(?:export[ \t]+)?VB_PROFILE[ \t]*=[ \t]*(['\"]?)" + esc
        + r"\1[ \t]*(?:#[^\r\n]*)?(?:\r?\n|$)",
        lambda m: "", text)
    return text


def set_default_text(text: str, profile: Optional[str]) -> str:
    if is_default(profile):
        return update_env_key(text, "VB_PROFILE", None)
    return update_env_key(text, "VB_PROFILE", profile)


def suggest_name(env: Dict[str, str]) -> str:
    taken = {p.lower() for p in discover_profiles(env)}
    for i in range(2, 99):
        if "v%d" % i not in taken:
            return "v%d" % i
    return "v2"


def bridge_default_port(user: str) -> int:
    digest = hashlib.sha1(user.encode("utf-8")).digest()
    return 65000 + int.from_bytes(digest[:4], "big") % 500


def _used_ports(env: Dict[str, str], user: str) -> set:
    used = set()
    env_user = get_ci(env, "VB_REMOTE_USER").strip() or user
    for u in (user, env_user):
        p = bridge_default_port(u)
        used.update((p, p + 1))
    for key, value in env.items():
        upper = key.upper()
        if upper.startswith("VB_REMOTE_PORT") or upper.startswith("VB_LOCAL_PORT"):
            try:
                used.add(int(value.strip()))
            except ValueError:
                pass
    return used


def pick_port_pair(env: Dict[str, str], user: str, name: str,
                   is_free: Callable[[int], bool]) -> Tuple[int, int]:
    used = _used_ports(env, user)
    seed = hashlib.sha256((user + "\0" + name.upper()).encode("utf-8")).digest()
    start = int.from_bytes(seed[:4], "big") % 250
    for i in range(250):
        c = 65000 + 2 * ((start + i) % 250)
        if c not in used and c + 1 not in used and is_free(c + 1):
            return c, c + 1
    raise VbError("profile.no_free_port")


def local_port_free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def load(path: Optional[Path] = None) -> Tuple[str, Dict[str, str]]:
    path = Path(path) if path is not None else paths.env_file()
    if not path.exists():
        return "", {}
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise VbError("env.not_utf8", {"path": str(path)})
    return text, read_env_text(text)


def save(path: Path, before: str, after: str) -> Optional[Path]:
    if before == after:
        return None
    return write_atomic_with_backup(Path(path), after)
