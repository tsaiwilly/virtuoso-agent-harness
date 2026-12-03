#!/usr/bin/env python3
"""Scan a tree for private data before it is published.

  python dev/check_public.py [--root .] [--names FILE] [--patterns FILE]

Rules: private-ip, user-path, private-key, email, citation, and private-name (--names: one name per line, matched
without regard to case) and private-pattern (--patterns: one regular expression per line, matched without regard to
case). In both files, lines starting with # are comments. A line containing the marker "public-scan: allow" is
skipped; use it only for test fixtures. Inside a git work tree only the files git would commit are read (tracked, or
untracked and not ignored); a root that git ignores, itself or through a folder above it, is read in full. Exit 1
when anything is found, 2 when a names or patterns file cannot be read, the patterns file holds a bad expression,
or there is no file to scan. Both files are UTF-8, with or without a byte order mark.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import unicodedata

ALLOW_MARKER = "public-scan: allow"
SKIP_DIRS = {".git", "node_modules", "dist", "__pycache__", ".venv"}
BINARY_EXT = {".png", ".jpg", ".gif", ".ico", ".exe", ".dll", ".zip", ".pyc"}
PLACEHOLDER_USERS = {"<user>", "user", "you", "someone", "u", "x", "alice"}

_USER_WIN = re.compile(r"\b[A-Za-z]:[\\/]+Users[\\/]+(<[^>\s]*>|[\w.-]+)", re.I)
# no trailing slash needed; the lookbehind keeps URL paths such as example.com/home/x out
_USER_NIX = re.compile(r"(?<![\w.])/(?:home|Users)/(<[^>\s]*>|[\w.-]+)")
_EMAIL = re.compile(r"(?<![\w.+-])([\w.+-]+)@((?:[\w-]+\.)+[A-Za-z]{2,})\b")
_ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net")
# text glued to a file mention such as @AGENTS.md (an import line in a string) is not an address
_FILE_TLDS = {"md", "py", "txt", "json", "yaml", "yml", "toml", "ts", "js", "mjs", "sh", "ps1", "csv", "il", "scs", "va"}

RULES = (
    ("private-ip", re.compile(r"(?<![\w.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)(?:\.\d{1,3}){2}(?![\w.])")),
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    ("citation", re.compile(r"\bet al\b|\barXiv\b|doi\.org/")),
)


def _user_path(line: str) -> bool:
    for rx in (_USER_WIN, _USER_NIX):
        for m in rx.finditer(line):
            name = m.group(1).lower()
            if not name.startswith("<") and name not in PLACEHOLDER_USERS:
                return True
    return False


def _email(line: str) -> bool:
    for m in _EMAIL.finditer(line):
        local, domain = m.group(1).lower(), m.group(2).lower()
        if local == "noreply" or domain.endswith(_ALLOWED_EMAIL_DOMAINS) or domain.rsplit(".", 1)[-1] in _FILE_TLDS:
            continue
        return True
    return False


def _name_patterns(names) -> list:
    return [re.compile(r"(?<![\w-])" + re.escape(n.strip()) + r"(?![\w-])", re.I) for n in names if n.strip()]


def _compiled(patterns) -> list:
    return [p if isinstance(p, re.Pattern) else re.compile(p, re.I) for p in patterns]


def scan_text(text: str, names: tuple[str, ...] = (), patterns: tuple = ()) -> list[tuple[int, str]]:
    """(line number, rule name) for each rule a line breaks; each rule at most once per line.

    patterns: compiled expressions (load_patterns) or strings, matched without regard to case.
    """
    return _scan_lines(text, _name_patterns(names), _compiled(patterns))


def _scan_lines(text: str, name_rx: list, pattern_rx: list) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for no, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARKER in line:
            continue
        hits = []
        if any(rx.search(line) for rx in name_rx):
            hits.append("private-name")
        if any(rx.search(line) for rx in pattern_rx):
            hits.append("private-pattern")
        if _user_path(line):
            hits.append("user-path")
        if _email(line):
            hits.append("email")
        for rule, rx in RULES:
            if rule not in hits and rx.search(line):
                hits.append(rule)
        found.extend((no, rule) for rule in hits)
    return found


def _git_listed(root: str):
    """Paths under root, relative to it, that git would commit (tracked, or untracked and not ignored).

    None, so that every file is read, when root is not inside a git work tree, when git cannot run, or when git ignores
    root itself or a folder above it (a root asked for by name is read in full, for example an unpacked release).
    """
    def git(*args):
        try:
            return subprocess.run(["git", "-C", root, *args], capture_output=True)
        except OSError:
            return None

    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    prefix = git("rev-parse", "--show-prefix")
    if listed is None or listed.returncode != 0 or prefix is None or prefix.returncode != 0:
        return None
    if prefix.stdout.strip():                          # below the top of the work tree: is root itself ignored?
        ignored = git("check-ignore", "-q", ".")
        if ignored is None or ignored.returncode != 1:  # 0: ignored; anything else: unsure, so read everything
            return None
    return {unicodedata.normalize("NFC", p) for p in listed.stdout.decode("utf-8", "replace").split("\0") if p}


def iter_files(root: str):
    """Relative paths (forward slashes, sorted) of the text files scan_tree reads."""
    listed = _git_listed(root)
    out = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in files:
            if os.path.splitext(f)[1].lower() in BINARY_EXT:
                continue
            rel = os.path.relpath(os.path.join(dirpath, f), root).replace("\\", "/")
            if listed is not None and unicodedata.normalize("NFC", rel) not in listed:
                continue
            out.append(rel)
    return sorted(out)


def _read_text(path: str):
    with open(path, "rb") as fh:
        data = fh.read()
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def scan_tree(root: str, names: tuple[str, ...] = (), patterns: tuple = (), files: list[str] | None = None) -> list[str]:
    """Findings as "relative/path:line: rule", in file order. files: iter_files(root), when the caller has it."""
    name_rx, pattern_rx = _name_patterns(names), _compiled(patterns)
    found = []
    for rel in iter_files(root) if files is None else files:
        text = _read_text(os.path.join(root, *rel.split("/")))
        if text is None:
            continue
        found.extend(f"{rel}:{no}: {rule}" for no, rule in _scan_lines(text, name_rx, pattern_rx))
    return found


def _list_lines(path: str) -> list[tuple[int, str]]:
    """(line number, stripped text) of the lines of path that are neither blank nor # comments. The file is UTF-8,
    with or without a byte order mark. ValueError naming the file when it cannot be read."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            lines = list(enumerate((ln.strip() for ln in fh), 1))
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"{path}: cannot be read ({getattr(e, 'strerror', None) or e})") from None
    return [(no, s) for no, s in lines if s and not s.startswith("#")]


def load_names(path: str) -> tuple[str, ...]:
    """The names in path, one per line (see _list_lines)."""
    return tuple(s for _, s in _list_lines(path))


def load_patterns(path: str) -> tuple:
    """One compiled expression (any case) per line of path (see _list_lines).

    ValueError naming the file and line when a line is not a valid regular expression.
    """
    out = []
    for no, s in _list_lines(path):
        try:
            out.append(re.compile(s, re.I))
        except re.error as e:
            raise ValueError(f"{path}:{no}: not a valid regular expression ({e})") from None
    return tuple(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--names", help="file with one private name per line")
    ap.add_argument("--patterns", help="file with one private regular expression per line")
    a = ap.parse_args(argv)
    try:
        names = load_names(a.names) if a.names else ()
        patterns = load_patterns(a.patterns) if a.patterns else ()
    except ValueError as e:
        print(f"error: {e}")
        return 2
    files = iter_files(a.root)
    count = len(files)
    if not count:
        print(f"error: no file to scan under {a.root}")
        return 2
    found = scan_tree(a.root, names, patterns, files)
    for line in found:
        print(line)
    if found:
        print(f"public scan: {len(found)} finding(s)")
        return 1
    print(f"public scan: 0 findings in {count} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
