#!/usr/bin/env python3
"""Build the skills-only release zip of virtuoso-agent-harness, after a privacy scan of every file in it.

  python dev/build_release.py --version 0.1.0 [--out dist] [--names FILE] [--patterns FILE]

The zip holds the committed files of what someone who only wants the skills needs: skills/, templates/,
integrations/, installer/, tools/install_skills.py, LICENSE, THIRD_PARTY_NOTICES.md, the READMEs, docs/, the CONTRIBUTING files, SECURITY.md and CHANGELOG.md (so the README links work in an
unzipped release). Any privacy finding (dev/check_public.py rules, plus the private names in --names FILE and the
private regular expressions in --patterns FILE) stops the build and leaves no zip behind; so do uncommitted changes in
the release scope and a folder that is not a git work tree. Every entry sits under a top-level folder named like the
zip, with Unix modes. The same input always gives the same zip bytes (sorted entries, fixed timestamps).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_public import load_names, load_patterns, scan_text  # noqa: E402

NAME = "virtuoso-agent-harness"
DIRS = ("skills", "templates", "integrations", "installer")
FILES = ("tools/install_skills.py", "LICENSE", "THIRD_PARTY_NOTICES.md")
OPTIONAL = ("README.md", "README.zh-TW.md", "docs", "CONTRIBUTING.md", "CONTRIBUTING.zh-TW.md", "SECURITY.md",
            "CHANGELOG.md")
STAMP = (2026, 1, 1, 0, 0, 0)


def _decode(data: bytes):
    """Text of a file for the privacy scan, None for binary content (same rule as check_public)."""
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _git(repo_root: str, *args: str) -> bytes:
    """Run git in repo_root and return stdout; RuntimeError when git is missing or the command fails."""
    try:
        r = subprocess.run(["git", *args], cwd=repo_root, capture_output=True)
    except (FileNotFoundError, NotADirectoryError) as e:
        raise RuntimeError(f"cannot run git ({e}); the release is built from committed files, so git is required") from e
    if r.returncode != 0:
        raise RuntimeError("git {} failed: {}".format(" ".join(args), r.stderr.decode("utf-8", "replace").strip()))
    return r.stdout


def release_files(repo_root: str) -> list[str]:
    """Repo-relative paths (forward slashes, sorted) of the committed files that go into the zip.

    RuntimeError when repo_root is not the top of a git work tree, when a required part is missing, or when a file in
    the release scope has uncommitted changes (the zip must match what is committed).
    """
    scope = list(DIRS + FILES + OPTIONAL)
    if _git(repo_root, "rev-parse", "--show-prefix").strip() or _git(repo_root, "rev-parse", "--is-inside-work-tree").strip() != b"true":
        raise RuntimeError(f"{repo_root} is not the top of a git work tree; the release is built from committed files only")
    dirty = _git(repo_root, "status", "--porcelain", "-z", "--untracked-files=no", "--", *scope).decode("utf-8", "replace")
    changed = [e[3:] for e in dirty.split("\0") if e]
    if changed:
        raise RuntimeError("uncommitted changes in the release scope, commit them first:\n  " + "\n  ".join(changed))
    tracked = [x for x in _git(repo_root, "ls-files", "-z", "--", *scope).decode("utf-8").split("\0") if x]
    tracked = [x for x in tracked if not x.endswith(".pyc") and "__pycache__" not in x.split("/")]
    for d in DIRS:
        if not any(x.startswith(d + "/") for x in tracked):
            raise RuntimeError(f"missing folder: {d}/")
    for f in FILES:
        if f not in tracked:
            raise RuntimeError(f"missing file: {f}")
    return sorted(tracked)


def committed_blobs(repo_root: str, files: list[str]) -> dict[str, bytes]:
    """The content of each file as committed at HEAD (what git stores, so the same on every platform)."""
    try:
        r = subprocess.run(["git", "cat-file", "--batch"], cwd=repo_root, capture_output=True,
                           input="".join(f"HEAD:{f}\n" for f in files).encode("utf-8"))
    except (FileNotFoundError, NotADirectoryError) as e:
        raise RuntimeError(f"cannot run git ({e})") from e
    out, pos = {}, 0
    for f in files:
        end = r.stdout.find(b"\n", pos)
        head = r.stdout[pos:end].split() if end >= 0 else []
        if len(head) != 3 or head[1] != b"blob":
            raise RuntimeError(f"{f} is not committed at HEAD")
        size = int(head[2])
        out[f] = r.stdout[end + 1:end + 1 + size]
        pos = end + 1 + size + 1
    return out


def build(repo_root: str, version: str, out_dir: str, names: tuple[str, ...] = (), patterns: tuple = ()) -> str:
    """Write <out_dir>/virtuoso-agent-harness-skills-<version>.zip and return its path.

    A zip of the same version from an earlier run is deleted first, so a refusal never leaves an old file behind.
    """
    path = os.path.join(out_dir, f"{NAME}-skills-{version}.zip")
    tmp = path + ".part"
    for stale in (path, tmp):
        if os.path.exists(stale):
            os.remove(stale)
    files = release_files(repo_root)
    blobs = committed_blobs(repo_root, files)
    findings = []
    for rel in files:
        text = _decode(blobs[rel])
        if text is not None:
            findings += [f"{rel}:{no}: {rule}" for no, rule in scan_text(text, names, patterns)]
    if findings:
        raise RuntimeError("privacy scan found {} problem(s), no zip written:\n  {}".format(len(findings), "\n  ".join(findings)))
    os.makedirs(out_dir, exist_ok=True)
    top = os.path.basename(path)[: -len(".zip")]
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in files:
                info = zipfile.ZipInfo(f"{top}/{rel}", STAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100000 | (0o755 if rel.endswith((".sh", ".csh")) else 0o644)) << 16
                z.writestr(info, blobs[rel])
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", default="dist")
    ap.add_argument("--names", help="file with one private name per line (kept outside the repo)")
    ap.add_argument("--patterns", help="file with one private regular expression per line (kept outside the repo)")
    ap.add_argument("--root", help="repo root (default: the repo this script lives in)")
    a = ap.parse_args(argv)
    repo = os.path.abspath(a.root) if a.root else os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    try:
        path = build(repo, a.version, a.out, load_names(a.names) if a.names else (),
                     load_patterns(a.patterns) if a.patterns else ())
    except (RuntimeError, ValueError) as e:
        print(e)
        return 1
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
