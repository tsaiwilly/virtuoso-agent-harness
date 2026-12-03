"""Prerequisite checks. Reports what is missing and suggests one install command; never runs it."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .messages import Msg, VbError

_HINTS = {
    "apt": "sudo apt install openssh-client python3-venv python3-tk",
    "dnf": "sudo dnf install openssh-clients {tk}",          # {tk}: tk_package()
    "zypper": "sudo zypper install openssh python3-tk",
}
_RHEL_TOKENS = ("rhel", "centos", "rocky", "almalinux")
# The Python that a RHEL-family release installs as python3, by major release.
_PLATFORM_PYTHON = {8: (3, 6), 9: (3, 9), 10: (3, 12)}
# Same table as installer/_pycheck.py, which cannot import this package on an old Python.
_PYTHON_HINTS = {
    "apt": "sudo apt install python3.9 python3.9-venv",
    "dnf": "sudo dnf install python39",
    "zypper": "sudo zypper install python39",
}
_FAMILY_TOKENS = (
    ("apt", ("debian", "ubuntu")),
    ("dnf", ("rhel", "fedora", "centos", "rocky", "almalinux")),
    ("zypper", ("suse",)),
)


def os_release(path: Path = Path("/etc/os-release")) -> Dict[str, str]:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return {}
    result: Dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        result[key.strip()] = value
    return result


def family(osrel: Dict[str, str]) -> str:
    tokens = ((osrel.get("ID") or "") + " " + (osrel.get("ID_LIKE") or "")).lower().split()
    for name, needles in _FAMILY_TOKENS:
        if any(n in t for t in tokens for n in needles):
            return name
    return ""


def tk_package(osrel: Dict[str, str], version: Tuple[int, ...]) -> str:
    """The dnf package with the Tk binding of the Python version that runs the installer.

    On a RHEL-family release, python3-tkinter belongs to the platform Python (3.6 on 8, 3.9 on 9, 3.12 on
    10); another Python has its own package (python39-tkinter, python3.11-tkinter). Fedora and releases
    not listed keep python3-tkinter.
    """
    tokens = ((osrel.get("ID") or "") + " " + (osrel.get("ID_LIKE") or "")).lower().split()
    if not any(n in t for t in tokens for n in _RHEL_TOKENS):
        return "python3-tkinter"
    try:
        major = int((osrel.get("VERSION_ID") or "").split(".")[0])
    except ValueError:
        return "python3-tkinter"
    platform = _PLATFORM_PYTHON.get(major)
    minor = int(version[1])
    if platform is None or (int(version[0]), minor) == platform:
        return "python3-tkinter"
    return ("python3%d-tkinter" if minor <= 9 else "python3.%d-tkinter") % minor


def _importable(runner, statement: str) -> bool:
    try:
        return runner.run([sys.executable, "-c", statement], timeout=30).code == 0
    except VbError:
        return False


def _hint(nt: bool, fam: str, table: Dict[str, str], code: str, osrel: Dict[str, str]) -> Msg:
    if nt:
        return Msg("prereq.hint_windows", "info")
    if fam:
        return Msg(code, "info", {"cmd": table[fam].format(tk=tk_package(osrel, sys.version_info[:2]))})
    return Msg("prereq.hint_generic", "info")


def check(runner, *, need_gui: bool = False, nt: Optional[bool] = None,
          osrel: Optional[Dict[str, str]] = None) -> Tuple[bool, List[Msg]]:
    msgs: List[Msg] = []
    old_python = sys.version_info[:2] < (3, 9)
    if old_python:
        msgs.append(Msg("prereq.python_old", "error",
                        {"version": "%d.%d" % (sys.version_info[0], sys.version_info[1])}))
    for tool in ("ssh", "ssh-keygen"):
        if not shutil.which(tool):
            msgs.append(Msg("prereq.missing", "error", {"item": tool}))
    if not _importable(runner, "import venv, ensurepip"):
        msgs.append(Msg("prereq.missing", "error", {"item": "venv"}))
    if need_gui and not _importable(runner, "import tkinter"):
        msgs.append(Msg("prereq.missing", "error", {"item": "tkinter"}))
    if not msgs:
        return True, []
    is_nt = os.name == "nt" if nt is None else nt
    rel: Dict[str, str] = {} if is_nt else (os_release() if osrel is None else osrel)
    fam = "" if is_nt else family(rel)
    hints: List[Msg] = []
    if len(msgs) > (1 if old_python else 0):
        hints.append(_hint(is_nt, fam, _HINTS, "prereq.hint", rel))
    if old_python:
        hints.append(_hint(is_nt, fam, _PYTHON_HINTS, "prereq.hint_python", rel))
    for hint in hints:
        if hint not in msgs:
            msgs.append(hint)
    return False, msgs
