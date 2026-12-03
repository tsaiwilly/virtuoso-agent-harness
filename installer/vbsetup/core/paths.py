"""Well-known locations. Everything derives from the home folder at call time, so tests can redirect it."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


def home() -> Path:
    return Path.home()


def vb_dir() -> Path:
    return home() / ".virtuoso-bridge"


def env_file() -> Path:
    return vb_dir() / ".env"


def toolkit_record() -> Path:
    return vb_dir() / "toolkit_dir.txt"


def settings_file() -> Path:
    return vb_dir() / "vbsetup.json"


def log_file() -> Path:
    return vb_dir() / "vbsetup.log"


def ssh_dir() -> Path:
    return home() / ".ssh"


def _is_nt(nt: Optional[bool]) -> bool:
    return os.name == "nt" if nt is None else nt


def venv_python(bridge_dir: Path, nt: Optional[bool] = None) -> Path:
    sub = ("Scripts", "python.exe") if _is_nt(nt) else ("bin", "python")
    return Path(bridge_dir) / ".venv" / sub[0] / sub[1]


def bridge_exe(bridge_dir: Path, nt: Optional[bool] = None) -> Path:
    sub = ("Scripts", "virtuoso-bridge.exe") if _is_nt(nt) else ("bin", "virtuoso-bridge")
    return Path(bridge_dir) / ".venv" / sub[0] / sub[1]
