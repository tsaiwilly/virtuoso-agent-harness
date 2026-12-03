"""The setup window's own tasks: skills, AGENTS.md and noVNC. They run on the Worker's thread as fn(ui).

Like the shared flows, each one checks its inputs, lists what it will do, asks through the Ui and only then
writes. The skills and rules functions get the kit's install_skills module (kit.install_skills_module()), so
the window copies exactly what `python3 installer install-skills` and `rules` copy. Nothing here imports
tkinter; the sentences are window sentences (gui.*).
"""
from __future__ import annotations

import os
import sys
from typing import Optional

from vbsetup import flows
from vbsetup.core import kit
from vbsetup.core.messages import Msg

VNC_TIMEOUT = 120
VNC_DISPLAYS = 100              # setup_vnc.py: display 0..99 is port 5900 + display, 100..65535 a port
RULES_ITEMS = {
    ("AGENTS.md", "new"): "gui.rules_agents_new",
    ("AGENTS.md", "save-as AGENTS.new.md"): "gui.rules_agents_save_as",
    ("AGENTS.md", "replace AGENTS.new.md"): "gui.rules_agents_replace_new",
    ("CLAUDE.md", "new"): "gui.rules_claude_new",
    ("CLAUDE.md", "append"): "gui.rules_claude_append",
    ("CLAUDE.md", "present"): "gui.rules_claude_present",
}


def _project(ui, project: Optional[str]) -> Optional[str]:
    """The chosen project folder as an absolute path, or None after telling the person what is wrong."""
    if not project:
        ui.emit(Msg("gui.need_folder", "warn"))
        return None
    path = os.path.abspath(os.path.expanduser(project))
    if not os.path.isdir(path):
        ui.emit(Msg("gui.folder_missing", "error", {"path": path}))
        return None
    return path


def _inside(path: str, folder: str) -> bool:
    real, top = (os.path.normcase(os.path.realpath(p)) for p in (path, folder))
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


def _hook_plan(tool, agent: str, dest: str) -> Msg:
    if agent == "opencode":
        target = tool.hook_target(dest)
        code = "gui.hook_plan_replace" if os.path.lexists(target) else "gui.hook_plan_new"
        return Msg(code, "info", {"path": target})
    if agent == "claude":
        return Msg("gui.hook_plan_claude")
    return Msg("gui.hook_plan_none", "info", {"agent": agent})


def install_skills(ui, tool, agent: str, scope: str, project: Optional[str], hook: bool) -> int:
    """Copy the kit's skills into the agent's folder for scope ("user", or "project" inside project)."""
    if scope == "project":
        project = _project(ui, project)
        if project is None:
            return 1
    dest = tool.skills_dest(agent, scope, project)
    if _inside(dest, tool.SKILLS_SRC):
        ui.emit(Msg("gui.skills_inside_kit", "error", {"path": dest}))
        return 1
    plan = tool.plan_skills(tool.SKILLS_SRC, dest)
    lines = [Msg("gui.skills_plan", "info", {"count": len(plan), "agent": agent, "path": dest})]
    for name, action in plan:
        code = "gui.skills_item_replace" if action == "replace" else "gui.skills_item_new"
        lines.append(Msg(code, "info", {"name": name}))
    if hook:
        lines.append(_hook_plan(tool, agent, dest))
    stamp = tool.new_stamp()                          # the folder the plan shows is the one the install uses
    backup = tool.backup_dir(dest, stamp)
    if any(action == "replace" for _, action in plan):
        lines.append(Msg("gui.skills_backup_plan", "info", {"path": backup}))
    if hook and agent == "opencode" and os.path.lexists(tool.hook_target(dest)):
        lines.append(Msg("gui.hook_backup_plan", "info",
                         {"path": tool.backup_dir(os.path.dirname(tool.hook_target(dest)), stamp)}))
    lines.append(Msg("gui.skills_others"))
    if not ui.confirm(lines):
        ui.emit(Msg("cli.declined", "warn"))
        return 1
    try:
        tool.copy_skills(plan, tool.SKILLS_SRC, dest, stamp)
    except tool.InstallFailed as e:
        return _install_failed(ui, e)
    ui.emit(Msg("gui.skills_done", "ok", {"count": len(plan), "path": dest}))
    if any(action == "replace" for _, action in plan):
        ui.emit(Msg("gui.skills_backup_done", "ok", {"path": backup}))
    if hook:
        try:
            ui.raw(tool.install_hook(agent, dest, stamp))   # what to do next, as the command line prints it
        except tool.InstallFailed as e:
            return _install_failed(ui, e)
    return 0


def _install_failed(ui, e) -> int:
    ui.emit(Msg("gui.skills_failed", "error", {"name": e.name, "reason": e.reason}))
    if e.backups:
        ui.emit(Msg("gui.skills_failed_moved", "warn",
                    {"items": ", ".join(f"{n} -> {p}" for n, p in e.backups)}))
    return 1


def write_rules(ui, tool, project: Optional[str]) -> int:
    """AGENTS.md (and a CLAUDE.md that imports it) into a project; an existing AGENTS.md is never replaced."""
    project = _project(ui, project)
    if project is None:
        return 1
    plan = tool.plan_rules(project)
    lines = [Msg("gui.rules_plan", "info", {"path": project})]
    lines += [Msg(RULES_ITEMS[(name, action)]) for name, action in plan]
    if not ui.confirm(lines):
        ui.emit(Msg("cli.declined", "warn"))
        return 1
    written = tool.write_rules(plan, project)
    for path in written:
        ui.emit(Msg("gui.rules_wrote", "ok", {"path": path}))
    if any(os.path.basename(path) == "AGENTS.new.md" for path in written):
        ui.emit(Msg("gui.rules_merge", "warn"))
    return 0


def vnc_address(target: str) -> str:
    """host:display (0..99) or host:port (100..65535) -> the host:port a VNC viewer connects to.

    BadInput gui.vnc_need_target, gui.vnc_bad_target, or cli.bad_host (the SSH host rule) otherwise.
    """
    raw = (target or "").strip()
    if not raw:
        raise flows.BadInput("gui.vnc_need_target")
    bad = flows.BadInput("gui.vnc_bad_target", {"target": raw})
    if raw.startswith("["):
        host, sep, rest = raw[1:].partition("]")
        if not sep or not rest.startswith(":"):
            raise bad
        number, shown = rest[1:], "[%s]" % host
    else:
        host, sep, number = raw.rpartition(":")
        shown = host
    if not host or not number.isdigit() or not number.isascii():
        raise bad
    try:
        flows.check_target(host, None)          # the SSH host rule: no spaces, options, paths or quotes
    except flows.BadInput:
        raise bad from None
    value = int(number)
    if value > 65535:
        raise bad
    return "%s:%d" % (shown, 5900 + value if value < VNC_DISPLAYS else value)


def start_vnc(runner, ui, target: str) -> int:
    """Run setup_vnc.py --ensure for target and show what it printed: the noVNC address, or what is missing."""
    vnc_address(target)
    target = target.strip()
    ui.emit(Msg("gui.vnc_starting", "info", {"target": target}))
    res = runner.run([sys.executable, str(kit.vnc_script()), "--target", target, "--ensure"], timeout=VNC_TIMEOUT)
    ui.raw(res.out)
    ui.raw(res.err)
    if res.code != 0:
        ui.emit(Msg("gui.vnc_failed", "error", {"code": res.code}))
        return 1
    ui.emit(Msg("gui.vnc_ready", "ok"))
    return 0
