"""Every file that ships in skills/ must be free of site-specific values (all six folders, not only the
three checked by check_skill.py). Known shapes only: this cannot prove that no private value exists."""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.join(HERE, "..", "..", "skills")

SITE = re.compile(
    r"\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)(?:\.\d{1,3}){2}\b"   # private IPv4 ranges
    r"|[A-Za-z]:[\\/]+Users[\\/]+(?!<)[A-Za-z0-9._-]+"                          # a personal Windows profile path
    r"|/home/(?!<)[a-z][a-z0-9._-]*/"                                           # a personal Linux home
    r"|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")
EXAMPLE_USER = re.compile(r"(?i)\busername \(e\.g\., (?!eda_user\))")

BAD = ["host 192.168.7.9", "10.20.30.40:22", "172.16.0.5", r"C:\Users\someone\x", "/home/someone/work/",  # public-scan: allow (test fixture)
       "-----BEGIN OPENSSH PRIVATE KEY-----"]  # public-scan: allow (test fixture)
GOOD = ["127.0.0.1", "eda.example.com", r"%USERPROFILE%\.virtuoso-bridge", "0.0.1.0", r"C:\Users\<you>\x", "/home/<user>/"]


def shipped_files():
    for folder, dirs, files in os.walk(SKILLS):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if not name.endswith((".pyc", ".zip")):
                yield os.path.join(folder, name)


class TestPortableSkills(unittest.TestCase):
    def test_patterns_catch_invented_samples(self):
        for bad in BAD:
            self.assertRegex(bad, SITE)
        for good in GOOD:
            self.assertNotRegex(good, SITE)
        self.assertRegex("Username (e.g., somebody): ", EXAMPLE_USER)
        self.assertNotRegex("Username (e.g., eda_user): ", EXAMPLE_USER)

    def test_no_site_specific_value_in_any_shipped_file(self):
        hits = []
        for path in shipped_files():
            with open(path, encoding="utf-8", errors="replace") as fh:
                for number, line in enumerate(fh, 1):
                    if SITE.search(line) or EXAMPLE_USER.search(line):
                        hits.append(f"{os.path.relpath(path, SKILLS)}:{number}")
        self.assertEqual(hits, [], "site-specific values in shipped files")

    def test_vnc_launcher_takes_the_project_path_as_argument(self):
        with open(os.path.join(SKILLS, "vnc-connect", "start_virtuoso.csh"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("$argv[1]", text)
        self.assertNotRegex(text, r"(?m)^\s*cd\s+/")          # no hard-coded directory


if __name__ == "__main__":
    unittest.main()
