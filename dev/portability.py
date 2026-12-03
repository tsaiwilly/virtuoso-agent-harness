"""The non-portable rule check_skill.py applies to every .md and .py under skills/.

Skill text must work on Windows and Linux and in any agent, so it may not hard-code an OpenCode
install path, a Windows-only venv path, %USERPROFILE%, or OpenCode's @skill mention syntax.
A line naming both Windows and Linux is an explicit two-OS pair and is allowed.
"""
from __future__ import annotations

import re

SKILL_IDS = ("virtuoso-control", "virtuoso-design-sim", "virtuoso-bridge-setup",
             "analog-design-methodology", "serdes-circuit-anatomy", "vnc-connect")
NONPORTABLE = re.compile(
    r"\.opencode[\\/]skills"
    r"|Scripts\\python\.exe"
    r"|\.venv\\"
    r"|%USERPROFILE%"
    r"|(?<![\w.])@(?:" + "|".join(SKILL_IDS) + r")(?![\w-])"
)
EXEMPT_FILES = {"_paths.py"}


def nonportable(line: str) -> list[str]:
    """The non-portable snippets in one line; [] when it is portable or an explicit Windows/Linux pair."""
    if "Windows" in line and "Linux" in line:
        return []
    return [m.group(0) for m in NONPORTABLE.finditer(line)]
