"""Append-only run log with one-file rotation. Never raises."""
from __future__ import annotations

import os
from datetime import datetime, timezone

from .paths import log_file, vb_dir

MAX_BYTES = 1000000


def append(msg_text: str, level: str) -> None:
    try:
        vb_dir().mkdir(parents=True, exist_ok=True)
        log = str(log_file())
        try:
            if os.path.getsize(log) > MAX_BYTES:
                os.replace(log, log + ".1")
        except OSError:
            pass
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        text = " ".join(str(msg_text).splitlines()) if msg_text else ""
        with open(log, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("%s %s %s\n" % (stamp, str(level).upper(), text))
    except Exception:
        pass
