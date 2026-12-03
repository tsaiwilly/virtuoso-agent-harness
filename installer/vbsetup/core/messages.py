"""Message codes, the two language catalogs, and language detection."""
from __future__ import annotations

import json
import locale
import os
from pathlib import Path
from typing import Dict, Mapping, NamedTuple, Optional, Union

from vbsetup.core import paths

LEVELS = ("info", "ok", "warn", "error")
LANGS = ("en", "zh-TW")
I18N_DIR = Path(__file__).resolve().parent.parent / "i18n"


class Msg(NamedTuple):
    code: str
    level: str = "info"
    params: Optional[dict] = None


def _check_level(level: str) -> None:
    if level not in LEVELS:
        raise ValueError("bad message level: %r" % (level,))


class VbError(Exception):
    """An error that carries a message code. str(e) is the English sentence."""

    def __init__(self, msg_or_code: Union[Msg, str], params: Optional[dict] = None):
        if isinstance(msg_or_code, Msg):
            msg = msg_or_code
        else:
            msg = Msg(msg_or_code, "error", params or {})
        _check_level(msg.level)
        self.msg = msg
        super().__init__(msg.code)

    def __str__(self) -> str:
        return render(self.msg, "en")


_cache: Dict[str, Dict[str, str]] = {}


def load_catalog(lang: str) -> Dict[str, str]:
    if lang not in LANGS:
        lang = "en"
    if lang not in _cache:
        with open(I18N_DIR / (lang + ".json"), encoding="utf-8") as fh:
            _cache[lang] = json.load(fh)
    return _cache[lang]


def render(msg: Msg, lang: str) -> str:
    template = load_catalog(lang).get(msg.code)
    if template is None:
        template = load_catalog("en").get(msg.code)
    if template is None:
        return msg.code
    try:
        return template.format(**(msg.params or {}))
    except (KeyError, IndexError, ValueError):
        return template


def _read_settings() -> dict:
    try:
        with open(paths.settings_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _normalize(lang: object) -> Optional[str]:
    if not isinstance(lang, str):
        return None
    low = lang.strip().lower().replace("_", "-")
    if low.startswith("zh"):
        return "zh-TW"
    if low.startswith("en"):
        return "en"
    return None


def detect_lang(environ: Optional[Mapping[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    found = _normalize(env.get("VBSETUP_LANG"))
    if found:
        return found
    found = _normalize(_read_settings().get("lang"))
    if found:
        return found
    for key in ("LC_ALL", "LANG"):
        value = env.get(key)
        if value:
            return "zh-TW" if value.strip().lower().startswith("zh") else "en"
    try:
        loc = locale.getlocale()[0]
    except Exception:
        loc = None
    if loc and loc.lower().startswith(("zh", "chinese")):
        return "zh-TW"
    return "en"


def save_lang(lang: str) -> None:
    path = paths.settings_file()
    data = _read_settings()
    data["lang"] = lang
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
