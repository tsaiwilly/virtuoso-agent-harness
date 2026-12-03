#!/usr/bin/env python3
"""Install the virtuoso-agent-harness skills into an agent's skills folder, or the workspace rules into a project.

  python tools/install_skills.py skills --agent {claude,opencode,codex} --scope {user,project}
                                        [--project DIR] [--dest DIR] [--with-hook] [--yes] [--dry-run]
  python tools/install_skills.py rules  --project DIR [--yes] [--dry-run]

It always prints the plan (each target and what happens to it) first and writes only after you answer "y".
--dry-run prints the plan and stops. --yes skips the question; use it only when you already agreed.
A same-named skill is moved to <skills folder>.backup/<stamp>/ before it is replaced; skills you installed
from elsewhere are never touched; an existing AGENTS.md is never overwritten.
Standard library only, Python 3.9+, Windows and Linux.
"""
from __future__ import annotations

import argparse
import os
import secrets
import shutil
import sys
import time

KIT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SKILLS_SRC = os.path.join(KIT, "skills")
TEMPLATE = os.path.join(KIT, "templates", "AGENTS.template.md")
OPENCODE_HOOK = os.path.join(KIT, "integrations", "opencode", "design-flow")
PLUGIN = "virtuoso-agent-harness"
AGENT_DIRS = {
    "claude": {"user": "~/.claude/skills", "project": ".claude/skills"},
    "opencode": {"user": "~/.config/opencode/skills", "project": ".opencode/skills"},
    "codex": {"user": "~/.agents/skills", "project": ".agents/skills"},
}
IMPORT_LINE = "@AGENTS.md"


def _skill_names(src: str) -> list[str]:
    # every folder: vnc-connect holds the VNC/SSH helper scripts the other skills call, without a SKILL.md
    return sorted(d for d in os.listdir(src) if os.path.isdir(os.path.join(src, d)) and d != "__pycache__")


def plan_skills(src: str, dest: str) -> list[tuple[str, str]]:
    """(skill name, "new" or "replace") for every skill in src."""
    return [(n, "replace" if os.path.lexists(os.path.join(dest, n)) else "new") for n in _skill_names(src)]


def _ignore(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith(".pyc")]


def new_stamp() -> str:
    """UTC yyyymmddTHHMMSSZ plus 8 hex digits: one backup folder name per install."""
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(4)


def backup_dir(folder: str, stamp: str) -> str:
    """Where replaced items of `folder` go: a sibling `<folder>.backup/<stamp>`, never inside the scanned folder
    (an agent loads every folder it finds there, so a backup inside it would load as a duplicate skill)."""
    return os.path.normpath(folder) + ".backup" + os.sep + stamp


class InstallFailed(OSError):
    """A backup or copy step failed. `name` is the item, `reason` the system's words, `backups` the (name, moved-to)
    pairs already made by this run (their old versions are safe there)."""

    def __init__(self, name: str, reason: str, backups: list[tuple[str, str]]):
        super().__init__(f"{name}: {reason}")
        self.name, self.reason, self.backups = name, reason, backups


def _back_up(path: str, folder: str, stamp: str) -> str:
    """Move `path` (an item of `folder`) into backup_dir(folder, stamp); return its new location.
    On failure, remove the backup folders this call created (if empty) and re-raise."""
    root = backup_dir(folder, stamp)
    top = os.path.dirname(root)
    top_new = not os.path.isdir(top)
    root_new = not os.path.isdir(root)
    try:
        os.makedirs(root, exist_ok=True)
        moved = os.path.join(root, os.path.basename(os.path.normpath(path)))
        shutil.move(path, moved)
    except OSError:
        for made, folder_ in ((root_new, root), (top_new, top)):
            if made:
                try:
                    os.rmdir(folder_)
                except OSError:
                    pass
        raise
    return moved


def describe_failure(e: InstallFailed) -> str:
    """A plain sentence for the command line."""
    text = f"Stopped at {e.name}: {e.reason}. Nothing was deleted."
    if e.backups:
        text += "\nOlder versions already moved aside: " + ", ".join(f"{n} -> {p}" for n, p in e.backups)
    return text


def copy_skills(plan: list[tuple[str, str]], src: str, dest: str, stamp: str | None = None) -> None:
    """Copy each planned skill into dest; an existing same-named folder is moved to backup_dir(dest, stamp) first.
    Raises InstallFailed (naming the skill and the backups already made) on an OS error."""
    stamp = stamp or new_stamp()
    done: list[tuple[str, str]] = []
    try:
        os.makedirs(dest, exist_ok=True)
    except OSError as e:
        raise InstallFailed(dest, str(e), done) from e
    for name, action in plan:
        target = os.path.join(dest, name)
        try:
            if action == "replace" and os.path.lexists(target):
                done.append((name, _back_up(target, dest, stamp)))
            shutil.copytree(os.path.join(src, name), target, ignore=_ignore)
        except OSError as e:
            raise InstallFailed(name, str(e), done) from e


def hook_target(skills_dest: str) -> str:
    """Where install_hook puts the OpenCode design-flow hook for a skills folder."""
    return os.path.join(os.path.dirname(os.path.normpath(skills_dest)), "plugins", "design-flow")


def _hook_target(skills_dest: str) -> str:
    return hook_target(skills_dest)


def install_hook(agent: str, skills_dest: str, stamp: str | None = None) -> str:
    """Install the design-flow turn hook where the agent supports a copied one; return what to tell the user.
    An existing hook folder is moved to backup_dir(<its parent>, stamp) first."""
    if agent == "opencode":
        target = _hook_target(skills_dest)
        note = ""
        if os.path.lexists(target):
            try:
                moved = _back_up(target, os.path.dirname(target), stamp or new_stamp())
            except OSError as e:
                raise InstallFailed("design-flow hook", str(e), []) from e
            note = f"\nThe previous hook folder was moved to {moved}"
        try:
            shutil.copytree(OPENCODE_HOOK, target, ignore=_ignore)
        except OSError as e:
            raise InstallFailed("design-flow hook", str(e), []) from e
        return f"Design-flow hook installed: {target} (delete that folder to turn it off).{note}"
    if agent == "claude":
        if os.path.isfile(os.path.join(KIT, ".claude-plugin", "marketplace.json")):
            source = f'"{KIT}"'                 # running from a clone of the repository
        else:
            source = "tsaiwilly/virtuoso-agent-harness"  # the release zip holds no plugin files: add the GitHub repository
        return ("The Claude Code hook comes with the plugin. In Claude Code run:\n"
                f"  /plugin marketplace add {source}\n"
                f"  /plugin install {PLUGIN}@{PLUGIN}")
    return f"No design-flow hook for {agent}; the skills work without it."


def plan_rules(project: str) -> list[tuple[str, str]]:
    agents = "new"
    if os.path.lexists(os.path.join(project, "AGENTS.md")):
        agents = "replace AGENTS.new.md" if os.path.lexists(os.path.join(project, "AGENTS.new.md")) else "save-as AGENTS.new.md"
    claude_md = os.path.join(project, "CLAUDE.md")
    if not os.path.lexists(claude_md):
        claude = "new"
    else:
        with open(claude_md, "rb") as fh:
            lines = [ln.strip() for ln in fh.read().splitlines()]
        claude = "present" if IMPORT_LINE.encode() in lines else "append"
    return [("AGENTS.md", agents), ("CLAUDE.md", claude)]


def write_rules(plan: list[tuple[str, str]], project: str) -> list[str]:
    """Carry out plan_rules(); returns the files written."""
    written = []
    for name, action in plan:
        if name == "AGENTS.md":
            target = os.path.join(project, "AGENTS.md" if action == "new" else "AGENTS.new.md")
            shutil.copyfile(TEMPLATE, target)
            written.append(target)
        elif action == "new":
            target = os.path.join(project, "CLAUDE.md")
            with open(target, "wb") as fh:
                fh.write(IMPORT_LINE.encode() + b"\n")
            written.append(target)
        elif action == "append":
            target = os.path.join(project, "CLAUDE.md")
            with open(target, "rb") as fh:
                old = fh.read()
            eol = b"\r\n" if b"\r\n" in old else b"\n"
            with open(target, "ab") as fh:
                fh.write((b"" if not old or old.endswith((b"\n", b"\r")) else eol) + IMPORT_LINE.encode() + eol)
            written.append(target)
    return written


def confirm(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        answer = input(f"{question} [y/N] ")
    except EOFError:
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


def skills_dest(agent: str, scope: str, project: str | None = None, dest: str | None = None) -> str:
    """The skills folder for agent and scope ("user" or "project" inside project, default the current folder);
    dest overrides both."""
    if dest:
        return os.path.abspath(os.path.expanduser(dest))
    rel = AGENT_DIRS[agent][scope]
    if scope == "user":
        return os.path.abspath(os.path.expanduser(rel))
    return os.path.abspath(os.path.join(project or os.getcwd(), rel))


def _skills_dest(a) -> str:
    return skills_dest(a.agent, a.scope, a.project, a.dest)


def cmd_skills(a) -> int:
    dest = _skills_dest(a)
    src = os.path.normcase(os.path.realpath(SKILLS_SRC))
    real_dest = os.path.normcase(os.path.realpath(dest))
    if real_dest == src or real_dest.startswith(src + os.sep):
        print(f"Refusing to install into the kit's own skills folder: {dest}")
        return 2
    plan = plan_skills(SKILLS_SRC, dest)
    stamp = new_stamp()
    print(f"Plan: {len(plan)} skill(s) for {a.agent} ({'custom folder' if a.dest else a.scope + ' scope'}) -> {dest}")
    for name, action in plan:
        print(f"  {action:<8} {name}")
    hook_replaces = False
    if a.with_hook:
        if a.agent == "opencode":
            target = _hook_target(dest)
            hook_replaces = os.path.lexists(target)
            print(f"  {'replace' if hook_replaces else 'new':<8} design-flow hook -> {target}")
        else:
            print(f"  {'note':<8} design-flow hook: {'comes with the Claude Code plugin' if a.agent == 'claude' else 'none for ' + a.agent}")
    if any(action == "replace" for _, action in plan):
        print(f"Replaced skills are moved, not deleted: to {backup_dir(dest, stamp)}{os.sep}<name>")
    if hook_replaces:
        print(f"The replaced hook folder is moved to {backup_dir(os.path.dirname(_hook_target(dest)), stamp)}{os.sep}design-flow")
    print("Other skills in that folder are not touched.")
    if a.dry_run:
        return 0
    if not confirm("Install these skills?", a.yes):
        print("Nothing was written.")
        return 1
    try:
        copy_skills(plan, SKILLS_SRC, dest, stamp)
    except InstallFailed as e:
        print(describe_failure(e))
        return 1
    print(f"Installed {len(plan)} skill(s) into {dest}")
    if any(action == "replace" for _, action in plan):
        print(f"Previous versions of the replaced skills: {backup_dir(dest, stamp)}")
    if a.with_hook:
        try:
            print(install_hook(a.agent, dest, stamp))
        except InstallFailed as e:
            print(describe_failure(e))
            return 1
    return 0


def cmd_rules(a) -> int:
    project = os.path.abspath(a.project)
    if not os.path.isdir(project):
        print(f"No such project folder: {project}")
        return 2
    plan = plan_rules(project)
    print(f"Plan: workspace rules for {project}")
    notes = {"new": "create", "save-as AGENTS.new.md": "exists: save the rules as AGENTS.new.md, leave AGENTS.md as is",
             "replace AGENTS.new.md": "exists: replace the earlier AGENTS.new.md with the rules, leave AGENTS.md as is",
             "append": f"exists: append the line {IMPORT_LINE}", "present": f"exists and already has {IMPORT_LINE}: nothing to do"}
    for name, action in plan:
        print(f"  {name:<10} {action:<22} {notes[action]}")
    if a.dry_run:
        return 0
    if not confirm("Write these files?", a.yes):
        print("Nothing was written.")
        return 1
    written = write_rules(plan, project)
    for path in written:
        print(f"Wrote {path}")
    if any(p.endswith("AGENTS.new.md") for p in written):
        print("Merge AGENTS.new.md into your AGENTS.md yourself; AGENTS.md was not changed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("skills", help="copy the skills into an agent's skills folder")
    s.add_argument("--agent", choices=sorted(AGENT_DIRS), required=True)
    s.add_argument("--scope", choices=("user", "project"), default="user")
    s.add_argument("--project", help="project folder for --scope project (default: current folder)")
    s.add_argument("--dest", help="install into this skills folder instead")
    s.add_argument("--with-hook", action="store_true", help="also install the design-flow turn hook")
    s.add_argument("--yes", action="store_true", help="do not ask (only when you already agreed)")
    s.add_argument("--dry-run", action="store_true", help="print the plan only")
    r = sub.add_parser("rules", help="write AGENTS.md (and a CLAUDE.md that imports it) into a project")
    r.add_argument("--project", required=True)
    r.add_argument("--yes", action="store_true", help="do not ask (only when you already agreed)")
    r.add_argument("--dry-run", action="store_true", help="print the plan only")
    a = ap.parse_args(argv)
    return cmd_skills(a) if a.cmd == "skills" else cmd_rules(a)


if __name__ == "__main__":
    sys.exit(main())
