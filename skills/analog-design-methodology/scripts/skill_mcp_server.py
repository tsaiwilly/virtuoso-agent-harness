#!/usr/bin/env python3
"""Local MCP server: gives an agent (opencode or any MCP client) the skill knowledge and calculators as tools.

Standard library only. No network, no licence, no Virtuoso. Speaks MCP over stdio (one JSON-RPC message per line).

Tools
  skill_list    categories, files and titles of the installed skills
  skill_search  keyword search over sections; each result comes with ready-to-use skill_read arguments
  skill_read    outline of one file, or the text of one section
  run_tool      run an offline calculator of the skills (analog_calc, serdes_calc, spec_check, ...) by name

Set-up (run on the machine where the agent runs)
  python skill_mcp_server.py --selftest          start the server, call every tool, print PASS or FAIL
  python skill_mcp_server.py --opencode-config   print the registration for opencode with this machine's paths

The agent starts the server itself after registration; nothing has to be kept running by hand.
"""
import argparse
import contextlib
import io
import json
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import skill_search as ss  # noqa: E402

OWN_SKILL = ss.OWN_SKILL
PRIMARY = os.path.basename(OWN_SKILL)
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "analog-skills", "version": "0.1.0"}
MAX_CHARS = 20000
RUN_TIMEOUT_S = 120
# offline tools that may be run by name: {tool name: (skill folder name, script file)}
RUNNABLE = {
    "analog_calc": (PRIMARY, "analog_calc.py"),
    "serdes_calc": (PRIMARY, "serdes_calc.py"),
    "spec_check": (PRIMARY, "spec_check.py"),
    "gmid_lut": (PRIMARY, "gmid_lut.py"),
    "design_flow": (PRIMARY, "design_flow.py"),
    "netlist_tool": ("virtuoso-design-sim", "netlist_tool.py"),
    "op_table": ("virtuoso-design-sim", "op_table.py"),
    "results_to_csv": ("virtuoso-design-sim", "results_to_csv.py"),
    "wave_to_csv": ("virtuoso-design-sim", "wave_to_csv.py"),
    "wave_plot": ("virtuoso-design-sim", "wave_plot.py"),
    "schematic_layout_check": ("virtuoso-design-sim", "schematic_layout_check.py"),
    "canvas_import_audit": ("virtuoso-design-sim", "canvas_import_audit.py"),
    "netlist_anatomy": ("serdes-circuit-anatomy", "netlist_anatomy.py"),
}
INSTRUCTIONS = (
    "Analog and SerDes design knowledge plus calculators. "
    "1) skill_search with the block name and the symptom or spec (e.g. 'two-stage miller phase margin'). "
    "2) skill_read with the arguments printed under a result: read that section, not the whole file. "
    "3) run_tool for every calculation (never compute by hand); args ['-h'] lists the subcommands. "
    "Category names come from skill_list; do not guess them."
)


class ToolError(Exception):
    pass


def skill_dirs():
    return ss.sibling_skills(OWN_SKILL)


def runnable():
    out = {}
    parent = os.path.dirname(OWN_SKILL)
    for name, (skill, script) in RUNNABLE.items():
        path = os.path.join(parent, skill, "scripts", script)
        if os.path.isfile(path):
            out[name] = path
    return out


def tool_specs():
    return [
        {
            "name": "skill_list",
            "description": "List the knowledge categories, files and titles of the installed analog/SerDes/Virtuoso skills. "
                           "Use it when you do not know which block card or category exists.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "skill_search",
            "description": "Search the skill files by keywords and get the best sections with the matching lines. "
                           "Put the block name plus the symptom, spec or device in the query "
                           "(e.g. 'CTLE peaking negative capacitance', 'Maestro readback empty'). "
                           "Then call skill_read with the arguments printed under a result.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "keywords: block name, device, spec, symptom (English or Chinese)"},
                    "category": {"type": "string", "description": "optional exact category name from skill_list (e.g. blocks, serdes)"},
                    "top": {"type": "integer", "description": "number of results, default 5", "minimum": 1, "maximum": 10},
                },
                "required": ["query"],
            },
        },
        {
            "name": "skill_read",
            "description": "Read one section of a skill file (give 'section'), or the outline of the file (omit 'section'). "
                           "Copy 'path', 'section' and 'skill' from a skill_search result.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "skill-relative path, e.g. references/blocks/ldo.md"},
                    "section": {"type": "string", "description": "heading text; part of the heading is enough"},
                    "skill": {"type": "string", "description": f"skill folder name; default {PRIMARY}"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "run_tool",
            "description": "Run one offline calculator or converter of the skills and return its printed output. "
                           "Use it for every calculation instead of mental arithmetic. args ['-h'] lists the subcommands, "
                           "args ['<subcommand>', '-h'] lists its options. Relative file paths are relative to the project folder.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "enum": sorted(runnable()), "description": "tool name"},
                    "args": {"type": "array", "items": {"type": "string"},
                             "description": "command-line arguments, one string per argument, e.g. ['miller','--gbw','100e6','--cl','1p']"},
                },
                "required": ["tool"],
            },
        },
    ]


def need(arguments, key):
    value = arguments.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ToolError(f"missing required argument '{key}'")
    return value


def do_list(arguments):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ss.cmd_list(None, skill_dirs())
    return buf.getvalue().replace("search QUERY --category NAME", "skill_search with 'category'")


def do_search(arguments):
    query = str(need(arguments, "query"))
    category = arguments.get("category") or None
    try:
        top = max(1, min(10, int(arguments.get("top") or 5)))
    except (TypeError, ValueError):
        raise ToolError("'top' must be an integer from 1 to 10")
    corpus = ss.load_corpus(skill_dirs())
    if category:
        valid = sorted({s.category for s in corpus} | {f"{s.skill}/{s.category}" for s in corpus} | {s.skill for s in corpus})
        if category not in valid:
            raise ToolError(f"unknown category '{category}'. Valid names: " + ", ".join(valid))
    hits = ss.search(corpus, query, top=top, category=category)
    if not hits:
        return ("No section matches. Use other words (block name, device name, spec name, symptom) "
                "or call skill_list to see what exists.")
    out = []
    for rank, h in enumerate(hits, 1):
        s = h.section
        out.append(f"{rank}. [{s.skill}] {s.path} > {s.label()}")
        out.append("   read it: skill_read " + json.dumps({"path": s.path, "section": s.headings[-1], "skill": s.skill},
                                                         ensure_ascii=False))
        out.extend(f"      {line}" for line in h.snippets)
    return "\n".join(out)


def do_read(arguments):
    path = str(need(arguments, "path"))
    ns = argparse.Namespace(path=path, section=arguments.get("section") or None,
                            skill=arguments.get("skill") or None, max_lines=0)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = ss.cmd_show(ns, skill_dirs())
    text = buf.getvalue().replace("Run: python <skill>/scripts/skill_search.py list", "Call skill_list.") \
                         .replace('Print one section with --section "HEADING".', "Read one with the 'section' argument.")
    if code != 0:
        raise ToolError(text.strip() or f"cannot read '{path}'")
    return text


def split_args(args):
    if args is None:
        return []
    if isinstance(args, str):
        parts = shlex.split(args, posix=(os.name != "nt"))
        return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    if isinstance(args, list):
        return [str(a) for a in args]
    raise ToolError("'args' must be a list of strings, e.g. ['miller', '--gbw', '100e6']")


def do_run(arguments):
    tools = runnable()
    name = str(need(arguments, "tool"))
    if name not in tools:
        raise ToolError(f"unknown tool '{name}'. Available: " + ", ".join(sorted(tools)))
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        p = subprocess.run([sys.executable, tools[name], *split_args(arguments.get("args"))],
                           capture_output=True, env=env, timeout=RUN_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ToolError(f"{name} did not finish within {RUN_TIMEOUT_S} s")
    text = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace").strip()
    if err:
        text += ("\n" if text and not text.endswith("\n") else "") + err + "\n"
    if p.returncode != 0:
        text += f"[exit code {p.returncode}]\n"
    return text or "(no output)\n"


TOOLS = {"skill_list": do_list, "skill_search": do_search, "skill_read": do_read, "run_tool": do_run}


def call_tool(params):
    name = params.get("name")
    arguments = params.get("arguments") or {}
    try:
        if name not in TOOLS:
            raise ToolError(f"unknown tool '{name}'. Tools: " + ", ".join(sorted(TOOLS)))
        if not isinstance(arguments, dict):
            raise ToolError("'arguments' must be an object")
        text, is_error = TOOLS[name](arguments), False
    except ToolError as e:
        text, is_error = f"ERROR: {e}", True
    except Exception as e:  # a tool bug must never kill the server
        text, is_error = f"ERROR: {type(e).__name__}: {e}", True
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + f"\n... (output cut at {MAX_CHARS} characters; ask for a narrower section or query)"
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle(msg):
    """Return the response dict for one JSON-RPC message, or None for notifications."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    method, rid = msg.get("method"), msg.get("id")
    if "id" not in msg:  # notification
        return None
    params = msg.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_specs()}
    elif method == "tools/call":
        result = call_tool(params)
    elif method == "resources/list":
        result = {"resources": []}
    elif method == "resources/templates/list":
        result = {"resourceTemplates": []}
    elif method == "prompts/list":
        result = {"prompts": []}
    else:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve():
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # stray prints must never corrupt the protocol stream

    def send(obj):
        stdout.write(json.dumps(obj, ensure_ascii=True).encode("ascii") + b"\n")
        stdout.flush()

    for raw in iter(stdin.readline, b""):
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        for one in (msg if isinstance(msg, list) else [msg]):
            reply = handle(one)
            if reply is not None:
                send(reply)
    return 0


def selftest():
    def rpc(rid, method, params=None):
        return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}

    msgs = [
        rpc(0, "initialize", {"protocolVersion": VERSIONS[-1], "capabilities": {}, "clientInfo": {"name": "selftest", "version": "0"}}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        rpc(1, "tools/list"),
        rpc(2, "tools/call", {"name": "skill_list", "arguments": {}}),
        rpc(3, "tools/call", {"name": "skill_search", "arguments": {"query": "two-stage miller phase margin", "top": 3}}),
        rpc(4, "tools/call", {"name": "skill_read", "arguments": {"path": "SKILL.md"}}),
        rpc(5, "tools/call", {"name": "run_tool", "arguments": {"tool": "analog_calc", "args": ["ktc", "--c", "1p"]}}),
    ]
    data = "".join(json.dumps(m) + "\n" for m in msgs).encode("utf-8")
    p = subprocess.run([sys.executable, os.path.abspath(__file__)], input=data, capture_output=True, timeout=RUN_TIMEOUT_S)
    try:
        replies = {r.get("id"): r for r in (json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip())}
    except ValueError as e:
        print(f"FAIL  server wrote a line that is not JSON: {e}")
        return 1

    def text(rid):
        r = replies.get(rid, {}).get("result", {})
        return "" if r.get("isError") else "\n".join(c.get("text", "") for c in r.get("content", []))

    names = sorted(t["name"] for t in replies.get(1, {}).get("result", {}).get("tools", []))
    checks = [
        ("server starts and answers initialize", "protocolVersion" in replies.get(0, {}).get("result", {})),
        (f"tools listed: {', '.join(names) or 'none'}", names == sorted(TOOLS)),
        (f"skills found: {', '.join(os.path.basename(d) for d in skill_dirs())}", "[blocks]" in text(2)),
        ("skill_search finds the two-stage Miller card", "ota_two_stage_miller.md" in text(3)),
        ("skill_read prints an outline", "Outline of SKILL.md" in text(4)),
        (f"run_tool runs the calculators: {', '.join(sorted(runnable()))}", "64.37" in text(5)),
    ]
    ok = True
    for label, passed in checks:
        ok = ok and passed
        print(("ok    " if passed else "FAIL  ") + label)
    if not ok and p.stderr:
        print(p.stderr.decode("utf-8", "replace")[-2000:])
    print("SELFTEST PASS" if ok else "SELFTEST FAIL")
    return 0 if ok else 1


def opencode_config(name):
    if hasattr(sys.stdout, "reconfigure"):  # a path the console code page cannot show is printed escaped, not a crash
        sys.stdout.reconfigure(errors="backslashreplace")
    command = [sys.executable, os.path.abspath(__file__)]
    entry = {"type": "local", "command": command}
    quoted = " ".join(f'"{c}"' if " " in c else c for c in command)
    print("Register this server in opencode on THIS machine (the paths below are this machine's paths).")
    print("\nOption A - opencode command line, if your opencode has `opencode mcp add`:\n")
    print(f"  opencode mcp add {name} -- {quoted}")
    print("\nOption B - newer opencode config file (servers under mcp.servers). Merge into opencode.json:\n")
    print(json.dumps({"mcp": {"servers": {name: entry}}}, indent=2))
    print("\nOption C - older opencode config file (servers directly under mcp). Merge into opencode.json:\n")
    print(json.dumps({"mcp": {name: dict(entry, enabled=True)}}, indent=2))
    print("\nUse ONE option. Check with `opencode mcp list` (or /mcps inside opencode).")
    print(f"The model then sees the tools as {name}_skill_search, {name}_skill_read, {name}_skill_list, {name}_run_tool.")
    print("Test without opencode:  " + quoted + " --selftest")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true", help="start the server, call every tool, print PASS/FAIL")
    ap.add_argument("--opencode-config", action="store_true", help="print the opencode registration for this machine")
    ap.add_argument("--name", default="analog", help="server name used in the printed registration (default: analog)")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.opencode_config:
        return opencode_config(args.name)
    return serve()


if __name__ == "__main__":
    sys.exit(main())
