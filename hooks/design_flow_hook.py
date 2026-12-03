#!/usr/bin/env python3
"""Design-flow turn hook for Claude Code (the same behaviour as integrations/opencode/design-flow/index.ts).

The design tracker (design_flow.py) only helps when it is called. A model that continues an old plan after a
context compaction does not call it. This hook calls it for the model:
  - at every user message it runs `design_flow.py brief` and adds the answer to the conversation (the open gate,
    how to close it, a stall or stop notice); the same text is not sent twice in a row, and it is sent again after
    a compaction or resume;
  - after every run of design_flow.py (Bash, or run_tool of the `analog` MCP server) it refreshes that text;
  - inside a long turn it adds a DRIFT notice when many tool calls or new scripts in the design folder went by
    without running the tracker;
  - at the stop level of the tracker it denies the Write of a new script inside the design folder tree.
A user turn counts for the stall check only when the turn before it worked on the design, so questions and
unrelated tasks do not count. A project without a design_state.md is scanned once per user turn and left alone.
Nothing here ever blocks the user's message: any error ends with exit 0 and no output; the STOP deny is the only
refusal. The state lives in CLAUDE_PLUGIN_DATA, else in a temp folder of this user; on POSIX, a temp folder that
is a symlink, belongs to another user or is open to others is not used, and the hook then does nothing.

  run_python.sh design_flow_hook.py <session-start|prompt|pre-tool|post-tool>   (event JSON on stdin)
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

STATE = "design_state.md"
SKIP = {"node_modules", ".git", ".venv", "venv", "virtuoso-bridge-lite", "__pycache__", ".opencode", ".claude", "simulation"}
MAX_DEPTH = 3
MAX_ENTRIES = 3000
TIMEOUT_S = 20
LOCK_WAIT_S = 15     # parallel tool calls run their hooks at the same time: they take turns on the state
LOCK_STALE_S = 60    # a lock older than this was left by a killed process
PRUNE_DAYS = 14      # SessionStart deletes session files untouched for longer than this
DRIFT_CALLS = 25     # tool calls on the design in one turn without the tracker
DRIFT_SCRIPTS = 3    # new scripts in the design folder in one turn without the tracker
TRACKER_CMD = re.compile(r"""\bdesign_flow\.py["']?\s+(init|next|brief|gate|skip|reopen|decide|log|exception|note|status)\b""")
ROOT_DESIGN_TOKEN = re.compile(
    r"\b(design_state\.md|spec\.json|\.design_flow\.json|virtuoso-bridge|spectre|analog_calc|serdes_calc|gmid_lut|spec_check|"
    r"netlist_tool|netlist_anatomy|op_table|wave_plot|results_to_csv|export_view_image|symbol_gen|inspect_cell_info|"
    r"maestro_corners|create_and_run_maestro|run_spectre|run_variants)\b|\b[\w.-]+\.(scs|ocn|il|va|vams|s4p|sp|cir|raw|psf|csv|py)\b",
    re.I)
_RUN_TOOL = re.compile(r"^mcp__.*__run_tool$")
_DIR_ARG = re.compile(r"""--dir\s+(?:"([^"]+)"|'([^']+)'|([^\s"';&|)]+))""")     # DIR_ARG in index.ts is the same
_NAMED_LINE = re.compile(r"Design state file|設計進度檔")
_NAMED_PATH = re.compile(r"`([^`<>]*design_state\.md)`")
_EVENT_NAMES = {"prompt": "UserPromptSubmit", "post-tool": "PostToolUse"}
STOP_REFUSAL = (
    "design-flow: the open gate is at the STOP level, so {name} was not created. No new script now. "
    'Do one of: design_flow.py gate <ID> --evidence "<a result that passes>", design_flow.py skip <ID> --reason "...", '
    'design_flow.py decide --gate <ID> --user "<what the user chose>" (after the user answered), '
    "or ask the user with 2-3 options. Editing an existing script is still allowed.")


def plugin_root() -> str:
    return os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir() -> str:
    """CLAUDE_PLUGIN_DATA, else a folder in the temp folder: one per user (the uid in its name) on POSIX; on
    Windows the temp folder already belongs to the user."""
    name = "virtuoso-agent-harness-hook"
    if os.name == "posix":
        name += f"-{os.getuid()}"
    return os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), name)


def data_dir_usable() -> bool:
    """False when the state must not be kept: on POSIX the temp folder (created 0700 when missing) must be a real
    folder, owned by this user, closed to everyone else. Another user could plant one at that path to read or
    steer the state of this user's sessions."""
    if os.environ.get("CLAUDE_PLUGIN_DATA") or os.name != "posix":
        return True
    path = data_dir()
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    except OSError:
        return False
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077 == 0


def _is_file(path: str) -> bool:
    try:
        return os.path.isfile(path)
    except (OSError, ValueError):
        return False


def _age(folder: str) -> float:
    try:
        return os.stat(os.path.join(folder, STATE)).st_mtime
    except (OSError, ValueError):
        return 0.0


def state_folders(project: str) -> list[str]:
    """Folders holding design_state.md: paths named in AGENTS.md first, then folders found by scanning; newest first."""
    named: list[str] = []
    try:
        with open(os.path.join(project, "AGENTS.md"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not _NAMED_LINE.search(line):
                    continue
                for m in _NAMED_PATH.finditer(line):
                    p = os.path.abspath(os.path.join(project, m.group(1)))
                    if _is_file(p) and os.path.dirname(p) not in named:
                        named.append(os.path.dirname(p))
    except (OSError, ValueError):
        pass
    scanned: list[str] = []
    seen = 0

    def walk(folder: str, depth: int) -> None:
        nonlocal seen
        if seen > MAX_ENTRIES:
            return
        try:
            with os.scandir(folder) as it:
                entries = sorted(it, key=lambda e: e.name)
        except (OSError, ValueError):
            return
        seen += len(entries)
        resolved = os.path.abspath(folder)
        if any(e.name == STATE and e.is_file() for e in entries) and resolved not in named and resolved not in scanned:
            scanned.append(resolved)
        if depth >= MAX_DEPTH:
            return
        for e in entries:
            if e.is_dir(follow_symlinks=False) and e.name not in SKIP and not e.name.startswith("."):
                walk(e.path, depth + 1)

    walk(project, 0)
    return sorted(named, key=_age, reverse=True) + sorted(scanned, key=_age, reverse=True)


def run_brief(folder: str, *, prompt: bool, turn: bool) -> str:
    """Text of `design_flow.py brief` for this folder; "" when it cannot run."""
    tracker = os.path.join(plugin_root(), "skills", "analog-design-methodology", "scripts", "design_flow.py")
    if not _is_file(tracker):
        return ""
    cmd = [sys.executable, tracker, "brief"] + (["--prompt"] if prompt else []) + (["--turn"] if turn else []) + ["--dir", folder]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT_S, cwd=folder,
                           env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                           creationflags=0x08000000 if os.name == "nt" else 0)   # CREATE_NO_WINDOW
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    if r.returncode != 0:      # an error message or a half-printed block is not the design state: stay silent
        return ""
    return (r.stdout or b"").decode("utf-8", errors="replace").strip()


def _parts(path: str) -> list[str]:
    p = path.replace("\\", "/")
    if os.name == "nt":
        p = p.lower()
    return [x for x in posixpath.normpath(p).split("/") if x not in ("", ".")]


def in_design_tree(folder: str, path: str) -> bool:
    """True when path lies inside folder (subfolders too), but not under a tool, simulation or hidden folder."""
    fp, pp = _parts(folder), _parts(path)
    if len(pp) <= len(fp) or pp[:len(fp)] != fp:
        return False
    first = pp[len(fp)]
    return first not in SKIP and not first.startswith(".")


def ran_tracker(tool_name: str, tool_input: dict) -> bool:
    """True only when a tool call actually ran design_flow.py (not when it searched or read text naming it)."""
    if not isinstance(tool_input, dict):
        return False
    if tool_name == "Bash":
        return bool(TRACKER_CMD.search(str(tool_input.get("command") or "")))
    return bool(_RUN_TOOL.match(str(tool_name or ""))) and tool_input.get("tool") == "design_flow"


def tracker_dir_arg(project: str, tool_input: dict) -> str | None:
    """The --dir given to design_flow.py, as an absolute path, so switching designs moves the active folder."""
    if not isinstance(tool_input, dict):
        return None
    args = tool_input.get("args")
    if isinstance(args, list) and "--dir" in args:
        i = args.index("--dir")
        if i + 1 < len(args) and isinstance(args[i + 1], str):
            return os.path.abspath(os.path.join(project, args[i + 1]))
    text = args if isinstance(args, str) else str(tool_input.get("command") or tool_input.get("code") or "")
    m = _DIR_ARG.search(text)
    raw = m and (m.group(1) or m.group(2) or m.group(3))
    return os.path.abspath(os.path.join(project, raw)) if raw else None


def _slashed(text: str) -> str:
    return re.sub(r"\\+", "/", text).lower()


def in_folder(project: str, folder: str, tool_input: dict) -> bool:
    """True when a tool input works on the design: inside its folder, or (design at the project root) on design files."""
    if not folder:
        return False
    text = _slashed(json.dumps(tool_input or {}, ensure_ascii=False))
    rel = _slashed(_rel(project, folder))
    if rel == ".":
        return bool(ROOT_DESIGN_TOKEN.search(text))
    if _slashed(os.path.abspath(folder)) in text:
        return True
    return bool(re.search(r"(^|[^a-z0-9_.-])" + re.escape(rel) + r'(/|"|$)', text))


def _level(body: str) -> int:
    return 2 if re.search(r"^STOP: ", body, re.M) else 1 if re.search(r"^STALLED: ", body, re.M) else 0


def _rel(project: str, folder: str) -> str:
    try:
        return os.path.relpath(folder, project)
    except ValueError:          # another drive on Windows
        return folder


def build_block(project: str, folder: str, folders: list[str], selected: bool, body: str, notice: str = "") -> str:
    where = _rel(project, folder) if folder else "."
    others = sorted(_rel(project, f) for f in folders if f != folder)
    if others and not selected:
        head = f'Design tracker (workspace hook): newest of {len(folders)} designs here ("{where}"), read from its design_state.md.\n'
    else:
        head = (f'Design tracker (workspace hook): the present state of the design in "{where}", read from its design_state.md. '
                "It replaces any older plan in this conversation.\n")
    return (head
            + "Continue or status: do what NEXT says, then record it with design_flow.py gate. "
            + "The user asks for a change or chooses an option: apply/record what the user said first (reopen or decide), "
              "then continue from the first affected gate. "
            + "Unrelated message: do that; this block is then only information.\n"
            + (f"OTHER  Other design(s) here: {', '.join(others)}. Follow the design the user's message names (--dir <folder>).\n"
               if others else "")
            + (notice + "\n" if notice else "")
            + body)


# ---- per-session state (one small JSON file per session; hooks run as separate processes) ----

def _fresh() -> dict:
    return {"touched": False, "calls": 0, "scripts": [], "told": 0, "level": 0, "selected": None,
            "last_block": "", "reinject": False, "scanned_for": "", "turn": 0, "all": [], "project": ""}


def _state_path(session_id: str) -> str:
    return os.path.join(data_dir(), "sessions", hashlib.sha1(session_id.encode("utf-8")).hexdigest() + ".json")


def _load(session_id: str) -> tuple[dict, bool]:
    """(state, may_save). A state file that exists but cannot be read now is not replaced by a fresh one."""
    st = _fresh()
    path = _state_path(session_id)
    if not os.path.exists(path):
        return st, True
    try:
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
    except ValueError:          # damaged: start over
        return st, True
    except OSError:             # busy or unreadable right now: keep what is on disk
        return st, False
    if isinstance(saved, dict):
        st.update({k: v for k, v in saved.items() if k in st})
    return st, True


def _save(session_id: str, st: dict) -> None:
    path = _state_path(session_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:     # Windows: another process has the file open for a moment
                if attempt == 4:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


@contextmanager
def _locked(path: str):
    """Hold <path>.lock while reading and writing the session state; go on without it after LOCK_WAIT_S."""
    lock = path + ".lock"
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT_S
    fd = None
    while fd is None and time.monotonic() < deadline:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - os.stat(lock).st_mtime > LOCK_STALE_S:
                    os.remove(lock)
                    continue
            except OSError:
                pass
            time.sleep(0.02)
        except OSError:                 # Windows: the lock is being deleted by its owner
            time.sleep(0.02)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
            try:
                os.remove(lock)
            except OSError:
                pass


def _prune_sessions() -> None:
    """Delete the session files untouched for PRUNE_DAYS whose session is not in a hook now (no .lock beside them)."""
    folder = os.path.join(data_dir(), "sessions")
    cutoff = time.time() - PRUNE_DAYS * 86400
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        try:
            if name.endswith(".json") and os.lstat(path).st_mtime < cutoff and not os.path.exists(path + ".lock"):
                os.remove(path)
        except OSError:
            pass                # in use or gone: try again at the next session start


def _refresh(st: dict, project: str) -> str:
    """The active design folder ("" when none); the project is scanned at most once per user turn."""
    key = f"{st['turn']}|{project}"
    if st["scanned_for"] != key:
        st["all"] = state_folders(project)
        st["scanned_for"] = key
    sel = st.get("selected")
    if sel and _is_file(os.path.join(sel, STATE)):
        return sel
    return st["all"][0] if st["all"] else ""


def _emit(st: dict, event: str, project: str, folder: str, body: str, notice: str = "") -> dict | None:
    if not body:
        st["last_block"] = ""
        return None
    block = build_block(project, folder, st["all"], bool(st.get("selected")) and folder == st.get("selected"), body, notice)
    if block == st["last_block"] and not st["reinject"]:
        return None
    st["last_block"] = block
    st["reinject"] = False
    return {"hookSpecificOutput": {"hookEventName": _EVENT_NAMES[event], "additionalContext": block}}


def handle(event: str, payload: dict) -> dict | None:
    """The hook JSON to print for one event, or None to print nothing."""
    session_id = str(payload.get("session_id") or "")
    # the folder Claude Code was started in; the event's cwd follows a `cd` inside Bash
    project = str(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
    if not session_id or event not in ("session-start", "prompt", "pre-tool", "post-tool"):
        return None
    if not data_dir_usable():
        return None             # no state, no tracker run, no file written: the tool call goes ahead
    with _locked(_state_path(session_id)):
        if event == "session-start":
            _prune_sessions()
        st, may_save = _load(session_id)
        out = _handle(st, event, project, payload)
        if may_save:
            try:
                _save(session_id, st)
            except OSError:
                pass            # the answer of this event still goes out
    return out


def _handle(st: dict, event: str, project: str, payload: dict) -> dict | None:
    out = None
    if event == "session-start":
        st["reinject"] = True
    elif event == "prompt":
        worked = bool(st["touched"])      # the turn that just ended worked on the design: one more turn on its gate
        st.update(calls=0, told=0, touched=False, scripts=[], turn=int(st["turn"]) + 1, project=project)
        folder = _refresh(st, project)
        body = run_brief(folder, prompt=True, turn=worked) if folder else ""
        st["level"] = _level(body)
        out = _emit(st, event, project, folder, body)
    elif event == "pre-tool":
        out = _pre_tool(st, project, payload)
    elif event == "post-tool":
        out = _post_tool(st, project, payload)
    return out


def _target(project: str, tool_input: dict) -> str:
    raw = str(tool_input.get("file_path") or tool_input.get("path") or "")
    return os.path.join(project, raw) if raw else ""


def _pre_tool(st: dict, project: str, payload: dict) -> dict | None:
    tool_input = payload.get("tool_input")
    if payload.get("tool_name") != "Write" or not isinstance(tool_input, dict) or st["level"] != 2:
        return None
    full = _target(project, tool_input)
    if not full.lower().endswith(".py"):
        return None
    folder = _refresh(st, project)
    if not folder or not in_design_tree(folder, full) or _is_file(full):
        return None
    name = full.replace("\\", "/").rsplit("/", 1)[-1]
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": STOP_REFUSAL.format(name=name)}}


def _post_tool(st: dict, project: str, payload: dict) -> dict | None:
    tool = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if ran_tracker(tool, tool_input):
        explicit = tracker_dir_arg(project, tool_input)
        if explicit and _is_file(os.path.join(explicit, STATE)):
            st["selected"] = explicit
        st.update(calls=0, told=0, touched=True, scripts=[], scanned_for="")   # the tracker may have made a new design
        folder = _refresh(st, project)
        body = run_brief(folder, prompt=False, turn=False) if folder else ""
        st["level"] = _level(body)
        return _emit(st, "post-tool", project, folder, body)
    folder = _refresh(st, project)
    if not in_folder(project, folder, tool_input):
        return None
    st["touched"] = True
    st["calls"] = int(st["calls"]) + 1
    full = _target(project, tool_input)
    if tool == "Write" and full.lower().endswith(".py") and in_design_tree(folder, full):
        name = full.replace("\\", "/").rsplit("/", 1)[-1]
        if name not in st["scripts"]:
            st["scripts"].append(name)
    scripts = st["scripts"]
    due = st["calls"] >= DRIFT_CALLS * (st["told"] + 1) or (len(scripts) >= DRIFT_SCRIPTS and st["told"] == 0)
    if not due:
        return None
    body = run_brief(folder, prompt=False, turn=False)
    if not body:
        return None
    st["level"] = _level(body)
    st["told"] = int(st["told"]) + 1
    notice = (f"DRIFT  {st['calls']} tool calls"
              + (f" and {len(scripts)} new script(s) ({', '.join(scripts[:6])})" if scripts else "")
              + " on this design in this turn without design_flow.py. Unless the user asked for these exact steps in this "
                "turn, stop where you are. A result that already passes closes the gate: record it with design_flow.py gate. "
                "Otherwise do the one step under NEXT; do not start another script.")
    return _emit(st, "post-tool", project, folder, body, notice)


def main(argv: list[str]) -> int:
    try:
        event = argv[1] if len(argv) > 1 else ""
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if not isinstance(payload, dict):
            return 0
        out = handle(event, payload)
        if out:
            sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))
            sys.stdout.buffer.flush()
    except Exception:   # never block the user's message
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
