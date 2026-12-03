"""dev/tests/tempfiles.py: the tests' temp files and folders are gone once the test module that made them ends."""
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

import tempfiles  # noqa: E402


class TestTempfiles(unittest.TestCase):
    def test_remove_clears_read_only_files(self):
        """git leaves its object files read-only; on Windows that stops a plain rmtree."""
        root = tempfile.mkdtemp(prefix="tempfiles ")
        os.makedirs(os.path.join(root, "objects", "ab"))
        locked = os.path.join(root, "objects", "ab", "cdef")
        with open(locked, "w") as fh:
            fh.write("x")
        os.chmod(locked, stat.S_IREAD)
        os.chmod(os.path.join(root, "objects", "ab"), stat.S_IREAD | stat.S_IEXEC | stat.S_IWRITE)
        tempfiles.remove(root)
        self.assertFalse(os.path.exists(root))
        tempfiles.remove(root)                                     # already gone: no error

    def test_what_a_test_module_makes_is_removed_when_it_ends(self):
        with tempfile.TemporaryDirectory(prefix="tempfiles run ") as work:
            folder = os.path.join(work, "tmp")
            os.mkdir(folder)
            with open(os.path.join(work, "test_made_here.py"), "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent("""\
                    import os, unittest
                    import tempfiles

                    def helper():                         # a module-level helper, as the tests use
                        fd, path = tempfiles.mkstemp(suffix=".csv")
                        os.close(fd)
                        return path

                    class T(unittest.TestCase):
                        def test_a(self):
                            d = tempfiles.mkdtemp(prefix="made ")
                            open(os.path.join(d, "f.txt"), "w").close()
                            self.assertTrue(os.path.exists(helper()))

                        def test_b(self):
                            self.assertTrue(os.path.isdir(tempfiles.mkdtemp()))
                    """))
            env = dict(os.environ, TMP=folder, TEMP=folder, TMPDIR=folder, PYTHONPATH=HERE)
            r = subprocess.run([sys.executable, "-m", "unittest", "test_made_here"], cwd=work, env=env,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Ran 2 tests", r.stderr)
            self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    unittest.main()
