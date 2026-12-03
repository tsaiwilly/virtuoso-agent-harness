"""Bridge client: pinned, hash-checked source install, venv, pip, and per-profile CLI calls."""
from __future__ import annotations

import hashlib
import http.client
import os
import re
import shutil
import sys
import uuid
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Dict, List, Optional

from vbsetup.core import paths
from vbsetup.core.envfile import is_default, suffix, validate_name
from vbsetup.core.fsutil import make_dirs, reject_linked_ancestors, reject_shared_tree, unique_backup_path
from vbsetup.core.messages import VbError
from vbsetup.core.runner import Result

BRIDGE_COMMIT = "672b451416b1ef3cc560db4196365075e94c8d4e"
BRIDGE_ZIP_URL = "https://codeload.github.com/Arcadia-1/virtuoso-bridge-lite/zip/" + BRIDGE_COMMIT
BRIDGE_ZIP_SHA256 = "6BFB75C47BD3398543C92EA11BB5BAA47572944BB7ACE79245A6262723B73550"

CLIENT_DIR = "virtuoso-bridge-lite"
_CHILD_KEYS = ("VB_REMOTE_HOST", "VB_GUI_HOST", "VB_DEPLOY_HOST", "VB_DAEMON_HOST", "VB_SPECTRE_HOST",
               "VB_REMOTE_USER", "VB_JUMP_HOST", "VB_JUMP_USER", "VB_REMOTE_PORT", "VB_LOCAL_PORT",
               "VB_CLIENT_ID")
_DEFAULT_SHOWN = re.compile(r"(?m)^resolved profile[ \t]*:[ \t]*\(default\)[ \t\r]*$")
_LOAD_LINE = re.compile(r'load\("([^"]+)"\)')


def resolve_toolkit(explicit: Optional[str]) -> Path:
    if explicit:
        return Path(explicit)
    try:
        text = paths.toolkit_record().read_text(encoding="utf-8-sig").strip()
    except OSError:
        text = ""
    if text:
        recorded = Path(text)
        if (recorded / CLIENT_DIR / "pyproject.toml").is_file():
            return recorded
    return paths.home() / "virtuoso-toolkit"


def bridge_dir(toolkit: Path) -> Path:
    return Path(toolkit) / CLIENT_DIR


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    infos = zf.infolist()
    for info in infos:
        parts = info.filename.replace("\\", "/").split("/")
        first = parts[0]
        if first == "" or ".." in parts or (len(first) >= 2 and first[1] == ":"):
            raise VbError("bridge.zip_unsafe")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise VbError("bridge.zip_unsafe")
    root = Path(os.path.abspath(dest))
    for info in infos:
        target = Path(os.path.abspath(root / info.filename.replace("\\", "/")))
        if target != root and root not in target.parents:
            raise VbError("bridge.zip_unsafe")
    for info in infos:
        zf.extract(info, root)


def download(url: str, dest: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "vbsetup"})
    with urllib.request.urlopen(request, timeout=60) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


def _fetch_zip(zip_path: Path, local_zip: Optional[Path], fetch: Callable[[str, Path], None]) -> None:
    try:
        if local_zip is not None:
            shutil.copyfile(local_zip, zip_path)
        else:
            fetch(BRIDGE_ZIP_URL, zip_path)
    except (OSError, http.client.HTTPException) as exc:
        raise VbError("bridge.download_failed", {"detail": (str(exc) or type(exc).__name__)[:200]})


def check_location(toolkit: Path) -> None:
    """Never install through a link below home, nor inside a folder that other users can change."""
    reject_linked_ancestors(bridge_dir(toolkit))
    reject_shared_tree(Path(toolkit))


def _is_client_root(path: Path) -> bool:
    return (path / "pyproject.toml").is_file() and (path / "src" / "virtuoso_bridge").is_dir()


def install_source(toolkit: Path, *, local_zip: Optional[Path] = None,
                   expected_sha256: str = BRIDGE_ZIP_SHA256,
                   fetch: Callable[[str, Path], None] = download) -> Optional[Path]:
    dest = bridge_dir(toolkit)
    toolkit = Path(toolkit)
    check_location(toolkit)
    make_dirs(toolkit)
    tmp = toolkit / (".vb-client-" + uuid.uuid4().hex[:12])
    tmp.mkdir()
    try:
        zip_path = tmp / "client.zip"
        _fetch_zip(zip_path, local_zip, fetch)
        if sha256_file(zip_path).lower() != expected_sha256.strip().lower():
            raise VbError("bridge.hash_mismatch")
        staged = tmp / "src"
        try:
            with zipfile.ZipFile(zip_path) as zf:
                safe_extract(zf, staged)
        except zipfile.BadZipFile:
            raise VbError("bridge.zip_not_bridge")
        root = staged
        if not (root / "pyproject.toml").is_file():
            subs = [p for p in root.iterdir() if p.is_dir()]
            if len(subs) == 1:
                root = subs[0]
        if not _is_client_root(root):
            raise VbError("bridge.zip_not_bridge")
        backup: Optional[Path] = None
        if dest.exists():
            backup = unique_backup_path(dest)
            os.replace(dest, backup)
        try:
            os.replace(root, dest)
        except OSError as exc:
            if backup is not None and not dest.exists():
                os.replace(backup, dest)
            raise VbError("bridge.replace_failed", {"detail": (str(exc) or type(exc).__name__)[:200]})
        return backup
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _tail(result: Result, lines: int = 20) -> str:
    text = result.err or result.out or ""
    return "\n".join(text.splitlines()[-lines:])


def _ok(runner, argv: List[str], timeout: float) -> bool:
    try:
        return runner.run(argv, timeout=timeout).code == 0
    except VbError:
        return False


def ensure_venv(runner, bridge_dir: Path, python: str = sys.executable,
                nt: Optional[bool] = None) -> Optional[str]:
    venv = Path(bridge_dir) / ".venv"
    venv_py = paths.venv_python(bridge_dir, nt)
    moved: Optional[Path] = None
    if venv_py.exists():
        # pip, not just python: a venv made without the distribution's venv package has no pip.
        if _ok(runner, [str(venv_py), "-m", "pip", "--version"], 30):
            return None
        moved = unique_backup_path(venv)
        os.replace(venv, moved)
    res = runner.run([python, "-m", "venv", str(venv)], timeout=120)
    if res.code != 0:
        raise VbError("bridge.venv_failed", {"detail": _tail(res)})
    return str(moved) if moved is not None else None


def ensure_package(runner, bridge_dir: Path, nt: Optional[bool] = None) -> bool:
    venv_py = str(paths.venv_python(bridge_dir, nt))
    if paths.bridge_exe(bridge_dir, nt).exists() and _ok(runner, [venv_py, "-c", "import virtuoso_bridge"], 60):
        return False
    steps = ([venv_py, "-m", "pip", "install", "--upgrade", "pip"], 120), \
            ([venv_py, "-m", "pip", "install", "-e", str(bridge_dir)], 180)
    for argv, timeout in steps:
        res = runner.run(argv, timeout=timeout)
        if res.code != 0:
            raise VbError("bridge.pip_failed", {"detail": _tail(res)})
    return True


def child_env(profile: Optional[str]) -> Dict[str, None]:
    sfx = suffix(profile)
    env: Dict[str, None] = {"VB_PROFILE": None}
    for key in _CHILD_KEYS:
        env[key + sfx] = None
    return env


def bridge_argv(exe, args: List[str], profile: Optional[str], env_path) -> List[str]:
    if is_default(profile):
        return [str(exe), *args, "--env", str(env_path)]
    validate_name(profile)
    return [str(exe), *args, "-p", profile, "--env", str(env_path)]


def run_for_profile(runner, exe, args: List[str], profile: Optional[str], env_path, timeout: float) -> Result:
    argv = bridge_argv(exe, args, profile, env_path)
    env = child_env(profile)
    if is_default(profile):
        shown = runner.run([str(exe), "profile", "show", "--env", str(env_path)], timeout=15, env=env)
        if shown.code != 0 or not _DEFAULT_SHOWN.search(shown.out):
            raise VbError("bridge.default_unconfirmed")
    return runner.run(argv, timeout=timeout, env=env)


def parse_load_line(text: str) -> Optional[str]:
    match = _LOAD_LINE.search(text or "")
    return match.group(0) if match else None


def daemon_ok(text: str) -> bool:
    return "[daemon] OK" in (text or "")


def init_env(runner, exe, host: str, user: str) -> None:
    runner.run([str(exe), "init", "%s@%s" % (user, host)], timeout=30)
    if not paths.env_file().exists():
        raise VbError("bridge.init_failed")


def save_toolkit_record(toolkit: Path, exe) -> None:
    try:
        if not Path(exe).exists():
            return
        paths.vb_dir().mkdir(parents=True, exist_ok=True)
        paths.toolkit_record().write_bytes(str(toolkit).encode("utf-8"))
    except OSError:
        pass
