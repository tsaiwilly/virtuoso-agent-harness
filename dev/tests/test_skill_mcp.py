"""Offline protocol tests for scripts/skill_mcp_server.py (MCP over stdio, newline-delimited JSON-RPC).

The server is started as a real subprocess, exactly as an MCP client (opencode) starts it.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

# Child processes always write UTF-8 and the parent always decodes UTF-8, whatever the console code page
# (UTF-8 or a legacy ANSI/DBCS page) or PYTHONIOENCODING/PYTHONUTF8 of the terminal that runs the tests.
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.normpath(os.path.join(HERE, "..", "..", "skills"))
SERVER = os.path.join(SKILLS, "analog-design-methodology", "scripts", "skill_mcp_server.py")
INIT = {"jsonrpc": "2.0", "id": 0, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}}
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def talk(messages, cwd=None, raw_lines=()):
    """Send JSON-RPC messages (plus optional raw lines), close stdin, return (responses, raw stdout lines)."""
    data = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages) + "".join(x + "\n" for x in raw_lines)
    p = subprocess.run([sys.executable, SERVER], input=data.encode("utf-8"), capture_output=True, cwd=cwd, timeout=120)
    lines = [x for x in p.stdout.decode("utf-8").splitlines() if x.strip()]
    return [json.loads(x) for x in lines], lines


def call(name, arguments, cwd=None, rid=7):
    req = {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    responses, _ = talk([INIT, READY, req], cwd=cwd)
    reply = [r for r in responses if r.get("id") == rid][0]
    return reply


def text_of(reply):
    return "\n".join(c["text"] for c in reply["result"]["content"] if c["type"] == "text")


class TestProtocol(unittest.TestCase):
    def test_initialize_echoes_supported_version(self):
        responses, _ = talk([INIT])
        r = responses[0]["result"]
        self.assertEqual(r["protocolVersion"], "2024-11-05")
        self.assertIn("tools", r["capabilities"])
        self.assertTrue(r["serverInfo"]["name"])
        self.assertIn("skill_search", r["instructions"])

    def test_unknown_protocol_version_gets_a_supported_one(self):
        msg = json.loads(json.dumps(INIT))
        msg["params"]["protocolVersion"] = "1999-01-01"
        responses, _ = talk([msg])
        self.assertRegex(responses[0]["result"]["protocolVersion"], r"^20\d\d-\d\d-\d\d$")

    def test_notifications_get_no_reply_and_ping_works(self):
        responses, _ = talk([INIT, READY, {"jsonrpc": "2.0", "id": 5, "method": "ping"}])
        self.assertEqual([r["id"] for r in responses], [0, 5])
        self.assertEqual(responses[1]["result"], {})

    def test_unknown_method_and_bad_json_keep_the_server_alive(self):
        responses, _ = talk([INIT, {"jsonrpc": "2.0", "id": 1, "method": "nope/nope"}],
                            raw_lines=["this is not json", json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"})])
        by_id = {r.get("id"): r for r in responses}
        self.assertEqual(by_id[1]["error"]["code"], -32601)
        self.assertEqual(by_id[None]["error"]["code"], -32700)
        self.assertEqual(by_id[2]["result"], {})

    def test_stdout_is_json_only_and_ascii(self):
        _, lines = talk([INIT, READY, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        for line in lines:
            json.loads(line)
            line.encode("ascii")  # non-ASCII is \\u-escaped: safe on any console code page

    def test_tools_list(self):
        responses, _ = talk([INIT, READY, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        tools = {t["name"]: t for t in responses[1]["result"]["tools"]}
        self.assertEqual(sorted(tools), ["run_tool", "skill_list", "skill_read", "skill_search"])
        for t in tools.values():
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertTrue(t["description"])
        self.assertEqual(tools["skill_search"]["inputSchema"]["required"], ["query"])
        self.assertIn("analog_calc", tools["run_tool"]["inputSchema"]["properties"]["tool"]["enum"])

    def test_optional_listings_are_empty_not_errors(self):
        responses, _ = talk([INIT, {"jsonrpc": "2.0", "id": 1, "method": "resources/list"},
                             {"jsonrpc": "2.0", "id": 2, "method": "prompts/list"}])
        self.assertEqual(responses[1]["result"], {"resources": []})
        self.assertEqual(responses[2]["result"], {"prompts": []})


class TestKnowledgeTools(unittest.TestCase):
    def test_search_returns_ready_to_use_read_arguments(self):
        reply = call("skill_search", {"query": "phase interpolator uniform steps corners", "top": 3})
        text = text_of(reply)
        self.assertFalse(reply["result"].get("isError"))
        self.assertIn("references/serdes/phase_interpolator.md", text)
        arg_lines = [x.split("skill_read ", 1)[1] for x in text.splitlines() if "skill_read {" in x]
        self.assertTrue(arg_lines)
        args = json.loads(arg_lines[0])
        self.assertEqual(sorted(args), ["path", "section", "skill"])
        section = text_of(call("skill_read", args))
        self.assertIn(args["section"], section)

    def test_search_reaches_the_sibling_skill_and_accepts_chinese(self):
        self.assertIn("virtuoso-design-sim", text_of(call("skill_search", {"query": "Maestro read_results returns empty"})))
        self.assertIn("ota_two_stage_miller.md", text_of(call("skill_search", {"query": "相位裕度不夠 two-stage"})))

    def test_search_without_match_is_not_an_error_and_points_to_list(self):
        reply = call("skill_search", {"query": "zzzunknownword"})
        self.assertFalse(reply["result"].get("isError"))
        self.assertIn("skill_list", text_of(reply))

    def test_search_unknown_category_names_the_valid_ones(self):
        reply = call("skill_search", {"query": "sizing", "category": "nope"})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("serdes", text_of(reply))

    def test_list(self):
        text = text_of(call("skill_list", {}))
        for item in ("[blocks]", "[serdes]", "references/blocks/ldo.md", "virtuoso-design-sim"):
            self.assertIn(item, text)

    def test_read_outline_then_section(self):
        outline = text_of(call("skill_read", {"path": "references/blocks/ldo.md"}))
        self.assertIn("Device-by-device tuning", outline)
        section = text_of(call("skill_read", {"path": "references/blocks/ldo.md", "section": "debug table"}))
        self.assertTrue(section.startswith("## Debug table"))
        self.assertNotIn("## Trade-offs", section)

    def test_read_from_sibling_skill(self):
        text = text_of(call("skill_read", {"path": "references/troubleshooting.md", "skill": "virtuoso-design-sim"}))
        self.assertIn("Outline of references/troubleshooting.md", text)

    def test_read_rejects_paths_outside_the_skill(self):
        reply = call("skill_read", {"path": "../../../secret.md"})
        self.assertTrue(reply["result"]["isError"])

    def test_missing_required_argument_is_a_tool_error_with_a_hint(self):
        reply = call("skill_search", {})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("query", text_of(reply))

    def test_unknown_tool_is_a_tool_error_naming_the_tools(self):
        reply = call("nope", {})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("skill_search", text_of(reply))


class TestRunTool(unittest.TestCase):
    def test_calculator_with_argument_list(self):
        text = text_of(call("run_tool", {"tool": "analog_calc", "args": ["ktc", "--c", "1p"]}))
        self.assertIn("64.37", text)

    def test_calculator_with_one_argument_string(self):
        text = text_of(call("run_tool", {"tool": "analog_calc", "args": "ktc --c 1p"}))
        self.assertIn("64.37", text)

    def test_help_lists_subcommands(self):
        self.assertIn("miller", text_of(call("run_tool", {"tool": "analog_calc", "args": ["-h"]})))

    def test_relative_files_resolve_from_the_client_working_folder(self):
        with tempfile.TemporaryDirectory() as cwd:
            with open(os.path.join(cwd, "tb.scs"), "w", encoding="utf-8") as fh:
                fh.write('simulator lang=spectre\ninclude "m.scs" section=tt\nparameters W1=1u\ndc1 dc\n')
            text = text_of(call("run_tool", {"tool": "netlist_tool", "args": ["info", "tb.scs"]}, cwd=cwd))
        self.assertIn("W1=1u", text)

    def test_failing_command_reports_exit_code_but_is_a_normal_result(self):
        reply = call("run_tool", {"tool": "analog_calc", "args": ["nosuchcommand"]})
        self.assertFalse(reply["result"].get("isError"))
        self.assertIn("exit code", text_of(reply))

    def test_only_listed_tools_can_run(self):
        reply = call("run_tool", {"tool": "../../evil", "args": []})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("analog_calc", text_of(reply))


class TestSetupHelpers(unittest.TestCase):
    def test_selftest_passes(self):
        p = subprocess.run([sys.executable, SERVER, "--selftest"], capture_output=True, **UTF8, timeout=180)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("SELFTEST PASS", p.stdout)

    def test_opencode_config_prints_both_layouts_with_this_server_path(self):
        p = subprocess.run([sys.executable, SERVER, "--opencode-config", "--name", "analog"], capture_output=True, **UTF8)
        self.assertEqual(p.returncode, 0, p.stderr)
        blocks = []
        depth, start = 0, None
        for i, ch in enumerate(p.stdout):  # every top-level {...} block must be valid JSON
            if ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(json.loads(p.stdout[start:i + 1]))
        newer = [b for b in blocks if "servers" in b.get("mcp", {})][0]["mcp"]["servers"]["analog"]
        older = [b for b in blocks if "analog" in b.get("mcp", {})][0]["mcp"]["analog"]
        for entry in (newer, older):
            self.assertEqual(entry["type"], "local")
            self.assertTrue(os.path.samefile(entry["command"][-1], SERVER))
            self.assertTrue(os.path.isabs(entry["command"][0]))
        self.assertIn("opencode mcp add analog", p.stdout)


if __name__ == "__main__":
    unittest.main()
