"""Stop early, with a readable hint, when Python is older than 3.9.

This file and both __main__.py entry points must still parse and run on Python 3.6 (the system
python3 of older enterprise Linux), so they use no newer syntax, no __future__ import, and do
not import vbsetup before the version check. The sentences come from vbsetup/i18n/<lang>.json.
"""
import io
import json
import os
import sys

MINIMUM = (3, 9)
PYTHON_CMDS = {
    "apt": "sudo apt install python3.9 python3.9-venv",
    "dnf": "sudo dnf install python39",
    "zypper": "sudo zypper install python39",
}
_FAMILIES = (
    ("apt", ("debian", "ubuntu")),
    ("dnf", ("rhel", "fedora", "centos", "rocky", "almalinux")),
    ("zypper", ("suse",)),
)
_I18N = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vbsetup", "i18n")


def _lang(environ):
    picked = (environ.get("VBSETUP_LANG") or "").strip().lower()
    if picked.startswith("zh"):
        return "zh-TW"
    if picked.startswith("en"):
        return "en"
    for key in ("LC_ALL", "LANG"):
        value = (environ.get(key) or "").strip().lower()
        if value:
            return "zh-TW" if value.startswith("zh") else "en"
    return "en"


def _family(os_release_path):
    try:
        with io.open(os_release_path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except (IOError, OSError, ValueError):
        return ""
    tokens = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() in ("ID", "ID_LIKE"):
            tokens.extend(value.strip().strip("\"'").lower().split())
    for name, needles in _FAMILIES:
        for token in tokens:
            if any(needle in token for needle in needles):
                return name
    return ""


def _catalog(lang):
    try:
        with io.open(os.path.join(_I18N, lang + ".json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return {}


def message(version_info, environ, os_release_path="/etc/os-release"):
    """The 'too old' sentence and the install hint for this distribution family, one per line."""
    lang = _lang(environ)
    chosen, english = _catalog(lang), _catalog("en")

    def text(code):
        return chosen.get(code) or english.get(code) or code

    version = "%d.%d" % (version_info[0], version_info[1])
    lines = [text("prereq.python_old").replace("{version}", version)]
    family = _family(os_release_path)
    if family:
        lines.append(text("prereq.hint_python").replace("{cmd}", PYTHON_CMDS[family]))
    else:
        lines.append(text("prereq.hint_generic"))
    return "\n".join(lines) + "\n"


def too_old(version_info, environ=None, out=None, os_release_path="/etc/os-release"):
    """Print the hint for an interpreter older than MINIMUM; return the exit code 1."""
    text = message(version_info, os.environ if environ is None else environ, os_release_path)
    stream = sys.stderr if out is None else out
    try:
        stream.write(text)
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        stream.write(text.encode(enc, "replace").decode(enc))
    stream.flush()
    return 1
