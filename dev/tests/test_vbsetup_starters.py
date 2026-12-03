"""Starter prompts: the shared JSON files, the core reader, and the check against the Windows console."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

import vbsetup_fakes  # noqa: F401  (puts installer/ on sys.path)

from vbsetup.core import starters
from vbsetup.core.messages import VbError, load_catalog

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))

import check_starters  # noqa: E402

CONSOLE = os.path.join(REPO, "console-src", "VirtuosoBridgePanel.cs")
TEMPLATES = os.path.join(REPO, "templates")
COPY_AS_IS = ("s02", "s06", "s09", "s12")   # the titles marked 可直接複製 / copy as is
EN_GROUP_LABEL = {"start": "[Start]", "design": "[Design]", "verify": "[Verify]", "stuck": "[Stuck]", "tools": "[Tools]"}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def read_doc(lang):
    return json.loads(read(os.path.join(TEMPLATES, "starters.%s.json" % lang)))


def cs_literal(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\r\\n") + '"'


def fake_cs(titles, prompts):
    """C# text shaped like the console's starter dialog: two string arrays, prompts split over several literals."""
    def prompt_expr(p):
        lines = p.replace("{connection}", "{連線}").split("\n")
        parts = [cs_literal(ln + "\n") for ln in lines[:-1]] + [cs_literal(lines[-1])]
        return " +\n                ".join(parts)
    out = ["class Panel\n{\n    void Starters()\n    {\n        string[] titles =\n        {\n"]
    out += ["            %s,\n" % cs_literal(t) for t in titles]
    out.append("        };\n        string[] prompts =\n        {\n")
    out += ["            %s,\n\n" % prompt_expr(p) for p in prompts]
    out.append("        };\n    }\n}\n")
    return "".join(out)


class TestStarterFiles(unittest.TestCase):
    def test_counts_ids_groups_match(self):
        zh, en = starters.load("zh-TW"), starters.load("en")
        self.assertEqual(len(zh), 20)
        self.assertEqual(len(en), 20)
        self.assertEqual([s["id"] for s in zh], ["s%02d" % i for i in range(1, 21)])
        self.assertEqual([s["id"] for s in en], [s["id"] for s in zh])
        self.assertEqual([s["group"] for s in en], [s["group"] for s in zh])
        for s in zh + en:
            self.assertIn(s["group"], starters.GROUPS)
            self.assertEqual(set(s), {"id", "group", "title", "prompt"})
            self.assertTrue(s["title"].strip() and s["prompt"].strip(), s["id"])

    def test_zh_matches_console_titles(self):
        cs = read(CONSOLE)
        self.assertEqual(check_starters.compare(cs, read_doc("zh-TW"), read_doc("en")), [])
        titles, _ = check_starters.parse_console(cs)
        self.assertEqual([s["title"] for s in starters.load("zh-TW")], titles)

    def test_zh_prompts_are_the_console_prompts(self):
        # exported by program from the C# arrays: \r\n -> \n, {連線} -> {connection}, nothing else
        _, prompts = check_starters.parse_console(read(CONSOLE))
        expected = [p.replace("\r\n", "\n").replace("{連線}", "{connection}") for p in prompts]
        self.assertEqual([s["prompt"] for s in starters.load("zh-TW")], expected)
        self.assertEqual(check_starters.export_starters(read(CONSOLE)), read_doc("zh-TW")["starters"])

    def test_en_titles_carry_group_label_and_number(self):
        for i, s in enumerate(starters.load("en"), 1):
            self.assertTrue(s["title"].startswith("%s %d. " % (EN_GROUP_LABEL[s["group"]], i)), s["title"])

    def test_en_keeps_the_placeholder_structure(self):
        zh, en = starters.load("zh-TW"), starters.load("en")
        for z, e in zip(zh, en):
            self.assertEqual(e["prompt"].count("{connection}"), z["prompt"].count("{connection}"), z["id"])
            self.assertEqual(len(re.findall(r"\[Optional[^\]]*\]", e["prompt"])),
                             len(re.findall(r"［選填[^］]*］", z["prompt"])), z["id"])
            self.assertEqual(len(re.findall(r"<[^<>\n]+>", e["prompt"])),
                             len(re.findall(r"<[^<>\n]+>", z["prompt"])), z["id"])
            self.assertEqual(len(starters.unfilled_placeholders(e["prompt"])),
                             len(starters.unfilled_placeholders(z["prompt"])), z["id"])
            self.assertEqual(e["prompt"].count("\n"), z["prompt"].count("\n"), z["id"])
            self.assertNotRegex(e["prompt"], r"[\u3400-\u9fff\uff08\uff09\uff1a\uff0f\uff3b\uff3d]", z["id"])
            # skill names, script names and status words stay exactly as they are
            for token in (r"@[A-Za-z0-9_-]+", r"[A-Za-z0-9_]+\.py", r"\b(?:ASSUMED|PASS|FAIL|NOT RUN|INVALID|STOP)\b"):
                self.assertEqual(sorted(set(re.findall(token, e["prompt"]))),
                                 sorted(set(re.findall(token, z["prompt"]))), (z["id"], token))

    def test_intro_and_tips_are_agent_neutral(self):
        for lang in ("zh-TW", "en"):
            doc = starters.load_doc(lang)
            self.assertTrue(doc["intro"].strip(), lang)
            self.assertGreaterEqual(len(doc["tips"]), 8, lang)
            text = "\n".join([doc["intro"]] + doc["tips"])
            for console_only in ("「安裝 OpenCode Skills」", "下方按鈕", "主視窗", "plugins\\design-flow"):
                self.assertNotIn(console_only, text, lang)
            self.assertIn("<...>", doc["intro"], lang)
        self.assertIn("［選填：…］", starters.load_doc("zh-TW")["intro"])
        self.assertIn("[Optional: ...]", starters.load_doc("en")["intro"])
        self.assertIn("your agent", starters.load_doc("en")["intro"])

    def test_tips_agent_neutral_and_trimmed(self):
        """The tips name no detail of one agent (OpenCode's /reload or its plugins/design-flow folder; the
        design-flow hook itself may be named) and have no trailing whitespace; both languages have the same
        tips, and tip 9 still says where a new AGENTS.md goes when the project already has one."""
        docs = {lang: starters.load_doc(lang) for lang in ("zh-TW", "en")}
        self.assertEqual(len(docs["en"]["tips"]), len(docs["zh-TW"]["tips"]))
        for lang, doc in docs.items():
            for number, tip in enumerate(doc["tips"], 1):
                for detail in ("/reload", "design-flow/", "plugins/", "OpenCode"):
                    self.assertNotIn(detail, tip, (lang, number))
                for line in tip.split("\n"):
                    self.assertEqual(line, line.rstrip(), (lang, number))
                self.assertEqual(tip, tip.strip(), (lang, number))
            self.assertIn("AGENTS.new.md", doc["tips"][8], lang)


class TestFill(unittest.TestCase):
    def test_fill_and_connection_phrase(self):
        self.assertEqual(starters.connection_phrase(None, "zh-TW"), "預設連線（指令不帶 -p）")
        self.assertEqual(starters.connection_phrase("v2", "zh-TW"), "具名連線 v2（每個指令都帶 -p v2）")
        self.assertEqual(starters.connection_phrase(None, "en"), "the default connection (commands without -p)")
        self.assertEqual(starters.connection_phrase("v2", "en"), "the named connection v2 (every command with -p v2)")
        for default in ("", "default", "(default)", "DEFAULT"):
            self.assertEqual(starters.connection_phrase(default, "en"), starters.connection_phrase(None, "en"))
        phrase = starters.connection_phrase("v2", "zh-TW")
        self.assertEqual(starters.fill("盤點（{connection}）。再用 {connection}", phrase),
                         "盤點（具名連線 v2（每個指令都帶 -p v2））。再用 具名連線 v2（每個指令都帶 -p v2）")
        self.assertEqual(starters.fill("no placeholder", phrase), "no placeholder")
        for lang in ("zh-TW", "en"):
            phrase = starters.connection_phrase("v2", lang)
            for s in starters.load(lang):
                filled = starters.fill(s["prompt"], phrase)
                self.assertNotIn("{connection}", filled)
                self.assertEqual(phrase in filled, "{connection}" in s["prompt"], s["id"])

    def test_unfilled_placeholders_ignore_optional(self):
        text = "a <x> b ［選填：<y>］ c [Optional: <z>] d <w>\n［選填：\n<q>］ [Optional] e"
        self.assertEqual(starters.unfilled_placeholders(text), ["<x>", "<w>"])
        self.assertEqual(starters.unfilled_placeholders("x <a\nb> y"), [])
        self.assertEqual(starters.unfilled_placeholders("tb_<cell>, <Library>／<cell>"), ["<cell>", "<Library>", "<cell>"])
        self.assertEqual(starters.unfilled_placeholders("all filled in"), [])
        for lang in ("zh-TW", "en"):
            by_id = {s["id"]: s for s in starters.load(lang)}
            for sid, s in by_id.items():
                found = starters.unfilled_placeholders(s["prompt"])
                if sid in COPY_AS_IS:
                    self.assertEqual(found, [], (lang, sid))
                else:
                    self.assertTrue(found, (lang, sid))


class TestLoad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, lang, content):
        with open(os.path.join(self.tmp, "starters.%s.json" % lang), "w", encoding="utf-8") as fh:
            fh.write(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))

    def assert_unreadable(self, lang="en"):
        with self.assertRaises(VbError) as cm:
            starters.load(lang, folder=self.tmp)
        self.assertEqual(cm.exception.msg.code, "starters.unreadable")
        self.assertIn("starters.%s.json" % lang, cm.exception.msg.params["path"])
        return cm.exception

    def test_missing_or_malformed_file_is_unreadable(self):
        self.assert_unreadable()
        good = {"version": 1, "intro": "i", "tips": ["t"],
                "starters": [{"id": "s01", "group": "start", "title": "T", "prompt": "P"}]}
        self.write("en", good)
        self.assertEqual(starters.load("en", folder=self.tmp), good["starters"])
        bad_docs = ["{not json", [], {"version": 2, "starters": good["starters"]},
                    {"version": True, "starters": good["starters"]}, {"version": 1, "starters": []},
                    {"version": 1, "starters": [{"id": "s01", "group": "nap", "title": "T", "prompt": "P"}]},
                    {"version": 1, "starters": [{"id": "s01", "group": "start", "title": "T"}]},
                    {"version": 1, "starters": [{"id": "s01", "group": "start", "title": "T", "prompt": 3}]},
                    {"version": 1, "starters": good["starters"] * 2},
                    dict(good, tips="not a list"), dict(good, intro=["no"])]
        for doc in bad_docs:
            self.write("en", doc)
            self.assert_unreadable()
        with open(os.path.join(self.tmp, "starters.en.json"), "wb") as fh:
            fh.write(b"\xff\xfe\x00bad")
        self.assert_unreadable()

    def test_unknown_language_reads_english(self):
        self.assertEqual(starters.load("fr"), starters.load("en"))
        e = None
        try:
            starters.load("fr", folder=self.tmp)
        except VbError as exc:
            e = exc
        self.assertIsNotNone(e)
        self.assertIn("starters.en.json", e.msg.params["path"])

    def test_catalog_codes(self):
        for lang in ("en", "zh-TW"):
            cat = load_catalog(lang)
            for code in ("starters.conn_default", "starters.conn_named", "starters.unreadable",
                         "starters.title", "starters.pick", "starters.reset", "starters.copy", "starters.copied",
                         "starters.copied_unfilled", "starters.clipboard_busy", "starters.log_copied",
                         "starters.unfilled_confirm"):
                self.assertIn(code, cat, (lang, code))
            self.assertIn("{name}", cat["starters.conn_named"])
            self.assertIn("{path}", cat["starters.unreadable"])
            self.assertIn("{title}", cat["starters.log_copied"])
            self.assertIn("{fields}", cat["starters.unfilled_confirm"])


class TestCheckStarters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.zh, self.en = read_doc("zh-TW"), read_doc("en")
        self.titles = [s["title"] for s in self.zh["starters"]]
        self.prompts = [s["prompt"] for s in self.zh["starters"]]

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_starters.main(list(argv))
        return code, out.getvalue()

    def write_cs(self, titles, prompts):
        path = os.path.join(self.tmp, "Panel.cs")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fake_cs(titles, prompts))
        return path

    def test_check_starters_reports_mismatch(self):
        self.assertEqual(check_starters.compare(fake_cs(self.titles, self.prompts), self.zh, self.en), [])
        short = fake_cs(self.titles[:7] + self.titles[8:], self.prompts[:7] + self.prompts[8:])
        found = check_starters.compare(short, self.zh, self.en)
        self.assertTrue(found)
        self.assertTrue(any("count" in f and "19" in f and "20" in f for f in found), found)
        self.assertTrue(any(self.titles[8] in f for f in found), found)   # position 8 now holds title 9
        code, out = self.run_main("--console", self.write_cs(self.titles[:-1], self.prompts[:-1]),
                                  "--templates", TEMPLATES)
        self.assertEqual(code, 1)
        self.assertIn("mismatch", out)
        self.assertIn("count", out)

    def test_title_number_id_and_group_mismatches(self):
        changed = list(self.titles)
        changed[4] = changed[4].replace("規格", "規 格", 1)
        found = check_starters.compare(fake_cs(changed, self.prompts), self.zh, self.en)
        self.assertEqual(len(found), 1, found)
        self.assertIn("title 5", found[0])
        renumbered = list(self.titles)
        renumbered[2] = renumbered[2].replace("3.", "33.", 1)
        found = check_starters.compare(fake_cs(renumbered, self.prompts), self.zh, self.en)
        self.assertTrue(any("number" in f for f in found), found)
        en = json.loads(json.dumps(self.en))
        en["starters"][3]["group"] = "tools"
        en["starters"][5]["id"] = "s99"
        found = check_starters.compare(fake_cs(self.titles, self.prompts), self.zh, en)
        self.assertEqual(len(found), 2, found)
        self.assertTrue(any("group" in f and "s04" in f for f in found), found)
        self.assertTrue(any("s99" in f for f in found), found)
        zh = json.loads(json.dumps(self.zh))
        zh["starters"][0]["group"] = "design"
        en = json.loads(json.dumps(self.en))
        en["starters"][0]["group"] = "design"
        found = check_starters.compare(fake_cs(self.titles, self.prompts), zh, en)
        self.assertTrue(any("group" in f and "s01" in f for f in found), found)

    def test_main_passes_on_the_repo(self):
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("0 mismatches", out)

    def test_parse_console_handles_escapes_and_comments(self):
        cs = ('string[] titles =\n{\n    "a\\"b" + "\\\\c", // a comment, "not a string"\n'
              '    /* block */ "d\\r\\ne\\u0041",\n};\nstring[] prompts = { @"x""y\\z", };\n')
        titles, prompts = check_starters.parse_console(cs)
        self.assertEqual(titles, ['a"b\\c', "d\r\neA"])
        self.assertEqual(prompts, ['x"y\\z'])
        for broken in ('string[] prompts = { "a" };', 'string[] titles = { "a" "b" }; string[] prompts = {};',
                       'string[] titles = { "a" + }; string[] prompts = {};',
                       'string[] titles = { "a", x }; string[] prompts = {};',
                       'string[] titles = { "a\nb" }; string[] prompts = {};'):
            with self.assertRaises(ValueError, msg=broken):
                check_starters.parse_console(broken)

    def test_export_writes_only_with_force(self):
        cs = self.write_cs(self.titles[:2], self.prompts[:2])
        target = os.path.join(self.tmp, "starters.zh-TW.json")
        code, out = self.run_main("--console", cs, "--export", target)
        self.assertEqual(code, 0, out)
        doc = json.loads(read(target))
        self.assertEqual(doc["version"], 1)
        self.assertEqual(doc["starters"], self.zh["starters"][:2])
        with open(target, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "intro": "kept", "tips": ["kept tip"], "starters": []}, fh)
        before = read(target)
        code, out = self.run_main("--console", cs, "--export", target)
        self.assertNotEqual(code, 0)
        self.assertIn("--force", out)
        self.assertEqual(read(target), before)
        code, out = self.run_main("--console", cs, "--export", target, "--force")
        self.assertEqual(code, 0, out)
        doc = json.loads(read(target))
        self.assertEqual((doc["intro"], doc["tips"]), ("kept", ["kept tip"]))
        self.assertEqual(doc["starters"], self.zh["starters"][:2])

    def test_console_source_is_not_written(self):
        before = os.stat(CONSOLE).st_mtime_ns, read(CONSOLE)
        self.run_main()
        self.assertEqual((os.stat(CONSOLE).st_mtime_ns, read(CONSOLE)), before)


if __name__ == "__main__":
    unittest.main()
