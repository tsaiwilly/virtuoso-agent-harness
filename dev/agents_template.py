"""Checks for templates/AGENTS.template.md (the workspace rules the installer writes into a project).

check_skill.py runs check_agents_template() on every run; dev/tests/test_templates.py tests it.
Kept apart from check_skill.py because that script runs its whole check at import time.
"""
from __future__ import annotations

import os
import re

LIMIT_BYTES = 12_000            # always in context: small-context models must still fit it
SECTIONS = [str(n) for n in range(1, 8)]
NOT_SCRIPTS = {"opt7.py"}       # the template's example of a file NOT to create

_HEADING = re.compile(r"^## (\d+)\.", re.M)
_SCRIPT = re.compile(r"(?<![<\w-])[\w-]+\.py\b")
_TRAILING_VALUE = re.compile(r"`([^`]*)`\s*$")


def agents_outline(text: str) -> tuple[list[str], set[str]]:
    """(numbers of the '## N.' headings in order, script file names the text mentions)."""
    return _HEADING.findall(text), set(_SCRIPT.findall(text))


def project_context_values(text: str) -> list[str]:
    """The value in backticks at the end of each list item of the last '## ' section."""
    last = text[text.rfind("\n## ") + 1:] if "\n## " in text else ""
    values = []
    for line in last.splitlines()[1:]:
        if line.lstrip().startswith("- "):
            m = _TRAILING_VALUE.search(line)
            if m:
                values.append(m.group(1))
    return values


def _script_names(skills_root: str) -> set[str]:
    return {f for _, _, files in os.walk(skills_root) for f in files if f.endswith(".py")}


def check_agents_template(text: str, skills_root: str) -> list[str]:
    """One message per broken rule: size, sections 1-7, named scripts exist, placeholder-only context."""
    errors = []
    size = len(text.encode("utf-8"))
    if size > LIMIT_BYTES:
        errors.append(f"{size} bytes > budget {LIMIT_BYTES}")
    sections, scripts = agents_outline(text)
    if sections != SECTIONS:
        errors.append(f"sections {sections} != {SECTIONS}")
    missing = sorted(scripts - NOT_SCRIPTS - _script_names(skills_root))
    if missing:
        errors.append("names scripts no skill ships: " + ", ".join(missing))
    real = [v for v in project_context_values(text) if not v.startswith("<")]
    if real:
        errors.append("Project Context must hold <placeholders> only, found: " + ", ".join(real))
    return errors
