"""Starter prompts for the agent: read templates/starters.<lang>.json, fill in the connection, find unfilled fields.

File format: {"version": 1, "intro": str, "tips": [str], "starters": [{"id", "group", "title", "prompt"}]}.
A prompt holds {connection} where the chosen connection goes, <...> for what the person must fill in, and
optional sections (［選填：...］ in Chinese, [Optional: ...] in English) that may stay as they are.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional, Union

from . import envfile
from .messages import LANGS, Msg, VbError, render

GROUPS = ("start", "design", "verify", "stuck", "tools")
PLACEHOLDER = "{connection}"
TEMPLATES_DIR = Path(__file__).resolve().parents[3] / "templates"
_STARTER_KEYS = ("id", "group", "title", "prompt")
_DEFAULT_WORDS = ("", "default", envfile.DEFAULT)
# the console's rule: optional sections may keep their <...>; anything else in <...> on one line is unfilled
_OPTIONAL = re.compile(r"［選填[^］]*］|\[Optional[^\]]*\]")
_FIELD = re.compile(r"<[^<>\r\n]+>")


def _path(lang: str, folder: Optional[Union[str, Path]]) -> Path:
    if lang not in LANGS:
        lang = "en"
    return Path(folder if folder is not None else TEMPLATES_DIR) / ("starters.%s.json" % lang)


def _valid_starter(item: object) -> bool:
    return (isinstance(item, dict) and all(isinstance(item.get(k), str) and item[k].strip() for k in _STARTER_KEYS)
            and item["group"] in GROUPS)


def _valid(doc: object) -> bool:
    if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc["version"] != 1:
        return False
    items = doc.get("starters")
    if not isinstance(items, list) or not items or not all(_valid_starter(s) for s in items):
        return False
    if len({s["id"] for s in items}) != len(items):
        return False
    tips = doc.get("tips", [])
    return isinstance(doc.get("intro", ""), str) and isinstance(tips, list) and all(isinstance(t, str) for t in tips)


def load_doc(lang: str, folder: Optional[Union[str, Path]] = None) -> dict:
    """The whole starters file for lang (unknown languages read English): version, intro, tips, starters."""
    path = _path(lang, folder)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        doc = None
    if not _valid(doc):
        raise VbError("starters.unreadable", {"path": str(path)})
    return {"version": 1, "intro": doc.get("intro", ""), "tips": list(doc.get("tips", [])),
            "starters": [{k: s[k] for k in _STARTER_KEYS} for s in doc["starters"]]}


def load(lang: str, folder: Optional[Union[str, Path]] = None) -> List[dict]:
    """The starters for lang, in order; VbError("starters.unreadable") when the file is missing or malformed."""
    return load_doc(lang, folder)["starters"]


def connection_phrase(profile: Optional[str], lang: str) -> str:
    """The words that replace {connection}: the default connection, or a named one used with -p NAME."""
    if profile is None or profile.lower() in _DEFAULT_WORDS:
        return render(Msg("starters.conn_default"), lang)
    return render(Msg("starters.conn_named", "info", {"name": profile}), lang)


def fill(prompt: str, phrase: str) -> str:
    return prompt.replace(PLACEHOLDER, phrase)


def unfilled_placeholders(text: str) -> List[str]:
    """The <...> fields still in text, in order, leaving out those inside optional sections."""
    return _FIELD.findall(_OPTIONAL.sub("", text))
