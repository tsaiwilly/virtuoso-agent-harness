"""templates/AGENTS.template.md: size budget, sections, script names and placeholder-only Project Context."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))

from agents_template import agents_outline, check_agents_template, project_context_values  # noqa: E402

TEMPLATE = os.path.join(REPO, "templates", "AGENTS.template.md")
SKILLS = os.path.join(REPO, "skills")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class TestAgentsTemplate(unittest.TestCase):
    def setUp(self):
        self.text = read(TEMPLATE)

    def test_template_passes_checks(self):
        self.assertEqual(check_agents_template(self.text, SKILLS), [])

    def test_outline(self):
        sections, scripts = agents_outline(self.text)
        self.assertEqual(sections, ["1", "2", "3", "4", "5", "6", "7"])
        self.assertIn("design_flow.py", scripts)
        self.assertNotIn("name.py", scripts)      # from the `<name>.py` placeholder

    def test_project_context_has_placeholders_only(self):
        values = project_context_values(self.text)
        self.assertGreaterEqual(len(values), 5)
        for value in values:
            self.assertTrue(value.startswith("<"), value)

    def test_each_rule_reports(self):
        cases = {
            "bytes": self.text + "x" * 200,
            "sections": self.text.replace("## 6.", "## Six."),
            "nope_tool.py": self.text.replace("create_and_run_maestro.py", "nope_tool.py", 1),   # shorter: stays in budget
            "MY_LIB": self.text.replace("`<ask user or inspect ddGetLibList()>`", "`MY_LIB`", 1),
        }
        for needle, bad in cases.items():
            errs = check_agents_template(bad, SKILLS)
            self.assertEqual(len(errs), 1, (needle, errs))
            self.assertIn(needle, errs[0])


if __name__ == "__main__":
    unittest.main()
