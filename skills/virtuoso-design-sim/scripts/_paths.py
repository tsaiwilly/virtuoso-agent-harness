"""Path hints that differ between Windows and Linux (used in error messages only)."""
from __future__ import annotations

import os


def bridge_python_hint() -> str:
    """Where the Python that can import virtuoso_bridge usually lives on this OS."""
    if os.name == "nt":
        return "<toolkit>\\virtuoso-bridge-lite\\.venv\\Scripts\\python.exe"
    return "<toolkit>/virtuoso-bridge-lite/.venv/bin/python"
