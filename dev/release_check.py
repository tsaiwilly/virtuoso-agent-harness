#!/usr/bin/env python3
"""Run every automatic pre-release check in order and print one PASS or FAIL line for each.

  python dev/release_check.py [--names FILE] [--patterns FILE] [--version X]

Runs check_skill.py, the unit tests, check_public.py, check_starters.py and a trial build of the release zip into a
temporary folder (never dist/). --names goes to check_public.py and the build; --patterns also goes to check_skill.py.
The unit tests run with a temp folder of their own, and anything they leave there fails that step.
Then it checks the release version, which lives in three places: .claude-plugin/plugin.json, __version__ in
installer/vbsetup/__init__.py and SERVER_INFO in skill_mcp_server.py. It fails when one of them names no version or
when they differ. The trial build uses version 0.0.0-check; with --version X it builds X instead and also fails when
any of those places names another version. Exit 0 only when everything passes.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PY = [sys.executable, "-X", "utf8"]
REMINDER = "Reminder: review the draft release (files, notes, checksums) before you publish it."
MANIFESTS = (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json")
# Python files that name the version, read as text (never imported), and the pattern whose group 1 is the version
VERSION_PATTERNS = {
    "installer/vbsetup/__init__.py": r"""^__version__\s*=\s*["']([^"']+)["']""",
    "skills/analog-design-methodology/scripts/skill_mcp_server.py":
        r"""^SERVER_INFO\s*=\s*\{[^}]*["']version["']\s*:\s*["']([^"']+)["']""",
}
VERSION_PLACES = (MANIFESTS[0], *VERSION_PATTERNS)       # each must name the version


def run_command(cmd, env=None) -> int:
    """The default runner: run cmd in the repo root (with env, when given) and return its exit code."""
    return subprocess.call(list(cmd), cwd=REPO, env=env)


def run_unit_tests(runner) -> tuple[bool, list[str]]:
    """Run the unit tests with a temp folder of their own: (passed, names they left in it). The folder is removed."""
    folder = tempfile.mkdtemp(prefix="release-check-tests-")
    try:
        env = dict(os.environ, TMP=folder, TEMP=folder, TMPDIR=folder)
        ok = runner(PY + ["-m", "unittest", "discover", "-s", os.path.join(REPO, "dev", "tests")], env=env) == 0
        return ok, sorted(os.listdir(folder))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _read(rel: str) -> str:
    """The text of a repo file, or "" when it cannot be read."""
    try:
        with open(os.path.join(REPO, *rel.split("/")), encoding="utf-8") as fh:
            return fh.read()
    except (OSError, ValueError):
        return ""


def manifest_versions() -> list[tuple[str, str]]:
    """(repo-relative file, version) for every version found: each version field of the plugin manifests, then the
    version in each file of VERSION_PATTERNS. A file or field that cannot be read is left out."""
    found = []
    for rel in MANIFESTS:
        try:
            data = json.loads(_read(rel))
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        if isinstance(data.get("version"), str):
            found.append((rel, data["version"]))
        for p in data.get("plugins", []) if isinstance(data.get("plugins"), list) else []:
            if isinstance(p, dict) and isinstance(p.get("version"), str):
                found.append((rel, p["version"]))
    for rel, pattern in VERSION_PATTERNS.items():
        m = re.search(pattern, _read(rel), re.M)
        if m:
            found.append((rel, m.group(1)))
    return found


def version_checks(found: list[tuple[str, str]], wanted: str | None) -> list[tuple[str, bool]]:
    """(name, passed) for the version checks: every place in VERSION_PLACES names a version, they all agree and, when
    wanted is given, they all equal it."""
    listing = ", ".join(f"{rel} {v}" for rel, v in found)
    missing = [rel for rel in VERSION_PLACES if rel not in {r for r, _ in found}]
    versions = sorted({v for _, v in found})
    checks = []
    if missing:
        checks.append(("no version found in " + ", ".join(missing), False))
    if len(versions) > 1:
        checks.append(("versions differ: " + listing, False))
    elif versions and not missing:
        checks.append((f"versions agree ({versions[0]})", True))
    if wanted is not None:
        ok = bool(versions) and versions == [wanted]
        if not ok:
            checks.append((f"versions differ from --version {wanted}: " + (listing or "none found"), False))
        elif not missing:                       # a place with no version has failed above; no pass beside it
            checks.append((f"versions equal --version {wanted}", True))
    return checks


def main(argv=None, runner=run_command, out=print) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--names", help="file with one private name per line (kept outside the repo)")
    ap.add_argument("--patterns", help="file with one private regular expression per line (kept outside the repo)")
    ap.add_argument("--version", help="build and check this release version (default: a trial 0.0.0-check)")
    a = ap.parse_args(argv)
    names = ["--names", a.names] if a.names else []
    patterns = ["--patterns", a.patterns] if a.patterns else []
    dev = lambda f: os.path.join(REPO, "dev", f)  # noqa: E731
    results = []

    def record(name: str, ok: bool) -> None:
        results.append(ok)
        out("PASS " + name if ok else "FAIL " + name)

    record("check_skill", runner(PY + [dev("check_skill.py")] + patterns) == 0)
    ok, left = run_unit_tests(runner)
    shown = ", ".join(left[:5]) + (", ..." if len(left) > 5 else "")
    record(f"unit tests: {len(left)} entries left in the temp folder ({shown})" if left else "unit tests", ok and not left)
    record("check_public", runner(PY + [dev("check_public.py")] + names + patterns) == 0)
    record("check_starters", runner(PY + [dev("check_starters.py")]) == 0)
    version = a.version or "0.0.0-check"
    with tempfile.TemporaryDirectory(prefix="release-check-") as tmp:
        record("build_release", runner(PY + [dev("build_release.py"), "--version", version, "--out", tmp] + names + patterns) == 0)
    for name, ok in version_checks(manifest_versions(), a.version):
        record(name, ok)
    bad = results.count(False)
    out(f"{len(results) - bad} of {len(results)} checks passed" if not bad else f"{bad} of {len(results)} checks FAILED")
    out(REMINDER)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
