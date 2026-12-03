"""Temp files and folders for the tests, removed when the test module that made them ends.

mkdtemp and mkstemp take the arguments of tempfile.mkdtemp and tempfile.mkstemp. Module-level helpers can use them
too: the removal is registered with unittest.addModuleCleanup, so it runs after the test module that is running.
"""
import os
import shutil
import stat
import sys
import tempfile
import unittest


def _make_writable_and_retry(func, path, *_):
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
    func(path)


def remove(path):
    """Delete a file or a folder tree, read-only files included (git makes its object files read-only)."""
    if os.path.isdir(path) and not os.path.islink(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_make_writable_and_retry)
        else:
            shutil.rmtree(path, onerror=_make_writable_and_retry)
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def mkdtemp(**kwargs):
    path = tempfile.mkdtemp(**kwargs)
    unittest.addModuleCleanup(remove, path)
    return path


def mkstemp(**kwargs):
    fd, path = tempfile.mkstemp(**kwargs)
    unittest.addModuleCleanup(remove, path)
    return fd, path
