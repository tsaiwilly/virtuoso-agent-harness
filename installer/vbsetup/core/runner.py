"""Run child processes. Tests swap this class for a fake."""
from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional

from vbsetup.core.messages import Msg, VbError


@dataclass
class Result:
    code: int
    out: str
    err: str


def _kill_tree(proc: "subprocess.Popen", new_session: bool) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        elif new_session:
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def _merge_env(base: Mapping[str, str], overrides: Optional[Dict[str, Optional[str]]],
               nt: bool) -> Dict[str, str]:
    full = dict(base)
    for key, value in (overrides or {}).items():
        if nt:
            upper = key.upper()
            for existing in [k for k in full if k.upper() == upper]:
                del full[existing]
        else:
            full.pop(key, None)
        if value is not None:
            full[key] = value
    return full


class Runner:
    def run(self, argv: List[str], *, timeout: float, env: Optional[Dict[str, Optional[str]]] = None,
            input_text: Optional[str] = None, new_session: bool = False) -> Result:
        full = _merge_env(os.environ, env, os.name == "nt")
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        elif new_session:
            kwargs["start_new_session"] = True
        stdin = subprocess.PIPE if input_text is not None else subprocess.DEVNULL
        try:
            proc = subprocess.Popen(argv, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    env=full, **kwargs)
        except FileNotFoundError:
            raise VbError(Msg("run.not_found", "error", {"cmd": os.path.basename(str(argv[0]))}))
        data = input_text.encode("utf-8") if input_text is not None else None
        try:
            out, err = proc.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(proc, new_session)
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
            seconds = int(timeout) if float(timeout).is_integer() else timeout
            raise VbError(Msg("run.timeout", "error",
                              {"cmd": os.path.basename(str(argv[0])), "seconds": seconds}))
        return Result(proc.returncode, out.decode("utf-8", errors="replace").strip(),
                      err.decode("utf-8", errors="replace").strip())
