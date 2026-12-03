"""python3 -m vbsetup <command>, run from the installer folder.

Python 3.6 syntax only, and nothing from vbsetup.cli before the version check, so an old
interpreter prints the 'get Python 3.9' hint instead of a traceback.
"""
import os
import sys

if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from _pycheck import too_old
        sys.exit(too_old(sys.version_info))
    from vbsetup import cli
    sys.exit(cli.main())
