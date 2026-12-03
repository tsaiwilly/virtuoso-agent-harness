"""Every complete example command written in the skill's Markdown files must run without error."""
import os
import re
import shlex
import subprocess
import sys
import unittest

# Child processes always write UTF-8 and the parent always decodes UTF-8, whatever the console code page
# (UTF-8 or a legacy ANSI/DBCS page) or PYTHONIOENCODING/PYTHONUTF8 of the terminal that runs the tests.
UTF8 = dict(encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "skills", "analog-design-methodology"))
SCRIPTS = ("analog_calc.py", "serdes_calc.py")


def subcommands():
    table = {}
    for script in SCRIPTS:
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script), "-h"],
                             capture_output=True, **UTF8).stdout
        for cmd in re.search(r"\{([a-z0-9,_-]+)\}", out).group(1).split(","):
            table[cmd] = script
    return table


class TestDocCommands(unittest.TestCase):
    def test_examples_run(self):
        table = subcommands()
        ran = 0
        for d, _, files in os.walk(ROOT):
            for f in files:
                if not f.endswith(".md"):
                    continue
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    body = fh.read()
                for code in re.findall(r"`([^`\n]+)`", body):
                    c = re.sub(r"^(python <skill>/scripts/)?(analog|serdes)_calc\.py\s+", "", code).strip()
                    parts = c.split()
                    if not parts or parts[0] not in table:
                        continue
                    # skip templates with placeholders, file inputs, or flag-only mentions
                    if any(tok in c for tok in ("<", "..", ".csv", "|")) or not re.search(r"--[\w-]+[ =]-?[\d.]", c):
                        continue
                    p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", table[parts[0]]), *shlex.split(c)],
                                       capture_output=True, **UTF8)
                    self.assertEqual(p.returncode, 0, f"{f}: `{c}` failed:\n{p.stderr or p.stdout}")
                    ran += 1
        self.assertGreater(ran, 8, "expected to find runnable example commands in the docs")


if __name__ == "__main__":
    unittest.main()
