#!/usr/bin/env python3
"""Check the shared starter prompts against the Windows console's starter dialog.

  python dev/check_starters.py [--console FILE] [--templates DIR]
  python dev/check_starters.py --export FILE [--force]

The console (console-src/VirtuosoBridgePanel.cs) keeps its starters in two C# string arrays, `titles` and
`prompts`. The check compares templates/starters.zh-TW.json with them: the number of starters, the numbering
1..N, and every title word for word. It also compares the ids and groups of starters.zh-TW.json and
starters.en.json with each other (ids s01, s02, ... in order; each group follows the title's 【...】 prefix).
Each mismatch is printed on its own line; exit 1 when there is any, 0 when there is none.

--export writes the zh-TW starters parsed from the console to FILE (\\r\\n becomes \\n, {連線} becomes
{connection}), keeping the intro and tips already in FILE. An existing FILE is replaced only with --force.
The console source is only read, never written.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CONSOLE = os.path.join(REPO, "console-src", "VirtuosoBridgePanel.cs")
TEMPLATES = os.path.join(REPO, "templates")
ZH, EN = "starters.zh-TW.json", "starters.en.json"
GROUP_OF_PREFIX = {"開始": "start", "設計": "design", "驗證": "verify", "卡住": "stuck", "工具": "tools"}
_TITLE = re.compile(r"【([^】]+)】\s*(\d+)\.\s")
_ESCAPES = {"\\": "\\", '"': '"', "'": "'", "0": "\0", "a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r",
            "t": "\t", "v": "\v"}


# ---- C# string arrays -------------------------------------------------------------------------------------

def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _read_literal(text: str, i: int) -> tuple[str, int]:
    """Parse the C# string literal starting at text[i] ("..." or @"..."); return (value, index after it)."""
    out = []
    if text.startswith('@"', i):
        j = i + 2
        while j < len(text):
            if text[j] == '"':
                if text.startswith('""', j):
                    out.append('"')
                    j += 2
                    continue
                return "".join(out), j + 1
            out.append(text[j])
            j += 1
        raise ValueError("unterminated string at line %d" % _line(text, i))
    j = i + 1
    while j < len(text):
        c = text[j]
        if c == '"':
            return "".join(out), j + 1
        if c in "\r\n":
            raise ValueError("line break inside a string at line %d" % _line(text, j))
        if c == "\\":
            e = text[j + 1:j + 2]
            if e in _ESCAPES:
                out.append(_ESCAPES[e])
                j += 2
            elif e in ("u", "U"):
                width = 4 if e == "u" else 8
                digits = text[j + 2:j + 2 + width]
                if not re.fullmatch(r"[0-9A-Fa-f]{%d}" % width, digits):
                    raise ValueError("bad \\%s escape at line %d" % (e, _line(text, j)))
                out.append(chr(int(digits, 16)))
                j += 2 + width
            else:
                raise ValueError("unknown escape \\%s at line %d" % (e, _line(text, j)))
            continue
        out.append(c)
        j += 1
    raise ValueError("unterminated string at line %d" % _line(text, i))


def parse_array(cs_text: str, name: str) -> list[str]:
    """The elements of `string[] name = { ... };`: literals joined by +, separated by commas, comments allowed."""
    m = re.search(r"\bstring\s*\[\s*\]\s*" + re.escape(name) + r"\s*=\s*(?:new\s+string\s*\[\s*\]\s*)?\{", cs_text)
    if not m:
        raise ValueError("string[] %s not found" % name)
    items: list[str] = []
    parts: list[str] = []
    want_value = True          # a literal must come next (start of an element, or after +)
    i = m.end()
    while i < len(cs_text):
        c = cs_text[i]
        if c.isspace():
            i += 1
        elif cs_text.startswith("//", i):
            end = cs_text.find("\n", i)
            i = len(cs_text) if end < 0 else end + 1
        elif cs_text.startswith("/*", i):
            end = cs_text.find("*/", i + 2)
            if end < 0:
                raise ValueError("unterminated comment at line %d" % _line(cs_text, i))
            i = end + 2
        elif c == '"' or cs_text.startswith('@"', i):
            if not want_value:
                raise ValueError("missing + or , before the string at line %d of %s" % (_line(cs_text, i), name))
            value, i = _read_literal(cs_text, i)
            parts.append(value)
            want_value = False
        elif c == "+":
            if want_value:
                raise ValueError("+ without a string before it at line %d of %s" % (_line(cs_text, i), name))
            want_value = True
            i += 1
        elif c in ",}":
            if parts and want_value:
                raise ValueError("+ without a string after it at line %d of %s" % (_line(cs_text, i), name))
            if c == "," and not parts:
                raise ValueError("empty element at line %d of %s" % (_line(cs_text, i), name))
            if parts:
                items.append("".join(parts))
            parts, want_value = [], True
            i += 1
            if c == "}":
                return items
        else:
            raise ValueError("unexpected %r at line %d of %s" % (c, _line(cs_text, i), name))
    raise ValueError("string[] %s is not closed" % name)


def parse_console(cs_text: str) -> tuple[list[str], list[str]]:
    """(titles, prompts) as the console holds them (with its \\r\\n and {連線})."""
    return parse_array(cs_text, "titles"), parse_array(cs_text, "prompts")


# ---- starters ---------------------------------------------------------------------------------------------

def normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("{連線}", "{connection}")


def title_parts(title: str) -> tuple[str | None, int | None]:
    """(group, number) read from a console title such as 【開始】1. ...; None where it cannot be read."""
    m = _TITLE.match(title)
    if not m:
        return None, None
    return GROUP_OF_PREFIX.get(m.group(1)), int(m.group(2))


def export_starters(cs_text: str) -> list[dict]:
    """The zh-TW starters, built from the console's arrays."""
    titles, prompts = parse_console(cs_text)
    if len(titles) != len(prompts):
        raise ValueError("the console has %d titles but %d prompts" % (len(titles), len(prompts)))
    out = []
    for i, (title, prompt) in enumerate(zip(titles, prompts), 1):
        group, _ = title_parts(title)
        if group is None:
            raise ValueError("title %d has no known 【...】 group prefix: %s" % (i, title))
        out.append({"id": "s%02d" % i, "group": group, "title": normalize(title), "prompt": normalize(prompt)})
    return out


def _starters(doc: object, name: str, found: list[str]) -> list[dict]:
    items = doc.get("starters") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not all(isinstance(s, dict) for s in items):
        found.append("format: %s has no list of starters" % name)
        return []
    return items


def compare(cs_text: str, zh_doc: object, en_doc: object) -> list[str]:
    """Every mismatch, one line each; [] when the console titles, zh-TW and en agree."""
    found: list[str] = []
    try:
        titles = [normalize(t) for t in parse_array(cs_text, "titles")]
    except ValueError as e:
        return ["console: cannot read the titles array (%s)" % e]
    zh, en = _starters(zh_doc, ZH, found), _starters(en_doc, EN, found)

    if len(titles) != len(zh):
        found.append("count: the console has %d titles, %s has %d starters" % (len(titles), ZH, len(zh)))
    for where, seq in (("console", titles), (ZH, [s.get("title") for s in zh])):
        for i, title in enumerate(seq, 1):
            _, number = title_parts(title) if isinstance(title, str) else (None, None)
            if number != i:
                found.append("number: %s title %d is numbered %s: %s" % (where, i, number, title))
    for i, (want, s) in enumerate(zip(titles, zh), 1):
        if s.get("title") != want:
            found.append("title %d: console %r, %s %r" % (i, want, ZH, s.get("title")))

    if len(en) != len(zh):
        found.append("count: %s has %d starters, %s has %d" % (ZH, len(zh), EN, len(en)))
    for i, s in enumerate(zh, 1):
        sid, group = s.get("id"), s.get("group")
        if sid != "s%02d" % i:
            found.append("id: %s starter %d has id %r, expected 's%02d'" % (ZH, i, sid, i))
        title = s.get("title")
        prefix_group, _ = title_parts(title) if isinstance(title, str) else (None, None)
        if group != prefix_group:
            found.append("group: %s %s is %r, but its title prefix means %r" % (ZH, sid, group, prefix_group))
    for i, (z, e) in enumerate(zip(zh, en), 1):
        if e.get("id") != z.get("id"):
            found.append("id: starter %d is %r in %s but %r in %s" % (i, z.get("id"), ZH, e.get("id"), EN))
        if e.get("group") != z.get("group"):
            found.append("group: %s is %r in %s but %r in %s" % (z.get("id"), z.get("group"), ZH, e.get("group"), EN))
    return found


# ---- command line -----------------------------------------------------------------------------------------

def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def export(cs_text: str, path: str, force: bool) -> str | None:
    """Write the exported starters to path; return why it was refused, or None when written."""
    intro, tips = "", []
    if os.path.exists(path):
        if not force:
            return "refusing to replace %s; add --force to replace it (its intro and tips are kept)" % path
        try:
            old = json.loads(_read(path))
        except (OSError, ValueError) as e:
            return "cannot read %s to keep its intro and tips (%s)" % (path, e)
        if isinstance(old, dict):
            intro, tips = old.get("intro", ""), old.get("tips", [])
    doc = {"version": 1, "intro": intro, "tips": tips, "starters": export_starters(cs_text)}
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return None


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--console", default=CONSOLE, help="the console's C# source")
    ap.add_argument("--templates", default=TEMPLATES, help="folder with starters.zh-TW.json and starters.en.json")
    ap.add_argument("--export", metavar="FILE", help="write the zh-TW starters parsed from the console to FILE")
    ap.add_argument("--force", action="store_true", help="let --export replace an existing FILE")
    a = ap.parse_args(argv)
    try:
        cs_text = _read(a.console)
    except (OSError, ValueError) as e:
        print("cannot read the console source %s (%s)" % (a.console, e))
        return 2
    if a.export:
        try:
            refused = export(cs_text, a.export, a.force)
        except ValueError as e:
            refused = "cannot export: %s" % e
        if refused:
            print(refused)
            return 1
        print("wrote %s" % a.export)
        return 0
    docs = []
    for name in (ZH, EN):
        path = os.path.join(a.templates, name)
        try:
            docs.append(json.loads(_read(path)))
        except (OSError, ValueError) as e:
            print("cannot read %s (%s)" % (path, e))
            return 2
    found = compare(cs_text, docs[0], docs[1])
    for line in found:
        print(line)
    if found:
        print("starters check: %d mismatch(es)" % len(found))
        return 1
    print("starters check: 0 mismatches (%d starters)" % len(docs[0]["starters"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
