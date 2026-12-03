"""Locate the kit that ships next to the installer (skills, tools, VNC script)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .messages import VbError

_MODULE_NAME = "_vb_install_skills"


def _candidate() -> Path:
    return Path(__file__).resolve().parents[3]


def kit_root() -> Path:
    root = _candidate()
    if (root / "skills").is_dir() and (root / "tools" / "install_skills.py").is_file():
        return root
    raise VbError("kit.not_found")


def install_skills_module():
    path = kit_root() / "tools" / "install_skills.py"
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, str(path))
    if spec is None or spec.loader is None:
        raise VbError("kit.not_found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def vnc_script() -> Path:
    return kit_root() / "skills" / "vnc-connect" / "setup_vnc.py"
