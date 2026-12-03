"""Claude Code plugin and marketplace manifests: names, paths and hook wiring."""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "hooks"))

import design_flow_hook  # noqa: E402

NAME = "virtuoso-agent-harness"
EVENTS = {"SessionStart": "session-start", "UserPromptSubmit": "prompt", "PreToolUse": "pre-tool", "PostToolUse": "post-tool"}


def raw(rel):
    with open(os.path.join(REPO, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


class TestPluginManifest(unittest.TestCase):
    def setUp(self):
        self.raw_plugin, self.raw_market, self.raw_hooks = (
            raw(".claude-plugin/plugin.json"), raw(".claude-plugin/marketplace.json"), raw("hooks/hooks.json"))
        self.plugin, self.market, self.hooks = (json.loads(x) for x in (self.raw_plugin, self.raw_market, self.raw_hooks))

    def test_names_match_and_are_allowed(self):
        self.assertEqual(self.plugin["name"], NAME)
        self.assertEqual(self.market["name"], NAME)
        self.assertEqual(self.plugin["name"], self.market["plugins"][0]["name"])
        self.assertEqual(self.market["plugins"][0]["source"], "./")
        self.assertFalse(re.match(r"(claude|anthropic|anthropics|cc-plugin)-", self.plugin["name"]))

    def test_listing_metadata(self):
        self.assertEqual(self.plugin["author"], {"name": "tsaiwilly"})
        self.assertEqual(self.plugin["homepage"], "https://tsaiwilly.github.io/virtuoso-agent-harness/")
        self.assertEqual(self.plugin["repository"], "https://github.com/tsaiwilly/virtuoso-agent-harness")
        self.assertTrue(self.plugin["keywords"])
        for word in self.plugin["keywords"]:
            self.assertRegex(word, r"^[a-z0-9-]+$")

    def test_working_name_is_consistent(self):
        for rel in ("LICENSE", "README.md", "README.zh-TW.md", "dev/build_release.py", "THIRD_PARTY_NOTICES.md"):
            self.assertIn(NAME, raw(rel), rel)

    def test_every_plugin_root_path_exists(self):
        paths = re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\"\s\\]+)", self.raw_hooks + self.raw_plugin)
        self.assertGreaterEqual(len(paths), 3)
        for p in paths:
            self.assertTrue(os.path.exists(os.path.join(REPO, p)), p)

    def test_hook_events_and_handlers(self):
        self.assertEqual(set(self.hooks["hooks"]), set(EVENTS))
        for event, groups in self.hooks["hooks"].items():
            for group in groups:
                for h in group["hooks"]:
                    self.assertEqual(h["type"], "command")
                    self.assertLessEqual(h["timeout"], 60)
                    self.assertIn("run_python.sh", h["command"])
                    self.assertEqual(h["command"].split()[-1], EVENTS[event], event)
                    self.assertTrue(design_flow_hook.handle(EVENTS[event], {}) is None)   # a supported, silent event
        self.assertEqual(self.hooks["hooks"]["PreToolUse"][0]["matcher"], "Write")
        post = self.hooks["hooks"]["PostToolUse"][0]["matcher"]
        for tool in ("Bash", "Write", "Read", "Grep", "mcp__plugin_virtuoso-agent-harness_analog__run_tool"):
            self.assertTrue(re.fullmatch(post, tool), tool)

    def test_mcp_server_declared_in_manifest_only(self):
        server = self.plugin["mcpServers"]["analog"]
        self.assertEqual(server["command"], "bash")
        self.assertTrue(server["args"][-1].endswith("skill_mcp_server.py"))
        self.assertFalse(os.path.exists(os.path.join(REPO, ".mcp.json")))

    def test_setup_command_asks_before_writing(self):
        text = raw("commands/setup-workspace.md")
        self.assertIn("install_skills.py", text)
        self.assertIn("rules", text)
        self.assertIn("--dry-run", text)
        self.assertNotIn("--lang", text)
        self.assertIn("hooks/run_python.sh", text)          # finds python3.9 on RHEL 8, python on Windows


if __name__ == "__main__":
    unittest.main()
