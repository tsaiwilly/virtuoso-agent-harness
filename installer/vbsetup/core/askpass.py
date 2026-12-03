"""Standalone SSH_ASKPASS helper: prints the password handed over in the environment.

This file runs as its own script (it does not depend on the vbsetup package). It writes raw UTF-8 bytes
and never lets a traceback reach stderr.
"""
from __future__ import annotations

import os
import sys

try:
    if os.name == "nt":
        data = os.environ.get("VB_TEMP_ASKPASS", "").encode("utf-8")
    else:
        data = os.environb.get(b"VB_TEMP_ASKPASS", b"")
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
except Exception:
    os._exit(1)
sys.exit(0)
