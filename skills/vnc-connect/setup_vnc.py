#!/usr/bin/env python
"""
VNC Remote Desktop Proxy Setup
Standalone noVNC + websockify setup & background launcher for remote desktop access.
Never accepts, stores, or logs VNC passwords: enter passwords only inside the noVNC web UI.
"""

from __future__ import annotations

from pathlib import Path
import argparse
import hashlib
import importlib
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
import urllib.request
import webbrowser
import zipfile

NOVNC_VERSION = "1.5.0"
NOVNC_ARCHIVE_URL = f"https://github.com/novnc/noVNC/archive/refs/tags/v{NOVNC_VERSION}.zip"
# SHA-256 over the sorted (file name, SHA-256 of the file) list of that release. It is taken over the contents, not over
# the archive bytes, so it stays valid when the download site packs the same release again.
NOVNC_CONTENT_SHA256 = "aadd37376f1ab92ca80ae3272bc27aec2eb1a5408363c85c64aab7ba1af06c7c"

# pip and ensurepip refuse a Python that the system's package manager owns (PEP 668) with these words. They
# stand on the first line of the message, above the lines that a short reason keeps.
_SYSTEM_MANAGED_MARKERS = ("externally-managed-environment", "ensurepip is disabled")
OS_RELEASE = Path("/etc/os-release")
# Package-manager families by ID / ID_LIKE in os-release, in the setup installer's order (apt wins).
_OS_FAMILIES = (("apt", ("debian", "ubuntu")), ("dnf", ("rhel", "fedora", "centos", "rocky", "almalinux")))
_SYSTEM_PACKAGE = {"apt": "sudo apt install python3-websockify", "dnf": "sudo dnf install python3-websockify"}


def check_python():
    """Check Python installation"""
    if sys.version_info < (3, 8):
        v = sys.version_info
        print(f"ERROR: Python 3.8+ required (current: {v.major}.{v.minor}.{v.micro})")
        return False
    return True


def _run_quiet(args, timeout):
    """'' when the command succeeded, else the last lines of what it printed.

    When the output says that this Python is owned by the system's package manager (PEP 668), the reason is
    that one line instead: it is printed first, so the last lines do not show it.
    """
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    if result.returncode == 0:
        return ""
    for line in f"{result.stderr or ''}\n{result.stdout or ''}".splitlines():
        if any(marker in line for marker in _SYSTEM_MANAGED_MARKERS):
            return line.strip()
    tail = [ln.strip() for ln in (result.stderr or result.stdout or "").splitlines() if ln.strip()][-3:]
    return " | ".join(tail) or f"exit code {result.returncode}"


def _has_websockify():
    return importlib.util.find_spec("websockify") is not None


def _externally_managed():
    """Whether this Python carries the PEP 668 marker: an EXTERNALLY-MANAGED file in its standard library
    folder, outside a virtual environment (pip may install into a venv made from it)."""
    if sys.prefix != sys.base_prefix:
        return False
    try:
        stdlib = sysconfig.get_path("stdlib")
        return bool(stdlib) and (Path(stdlib) / "EXTERNALLY-MANAGED").is_file()
    except Exception:
        return False


def system_managed(websockify_reason: str) -> bool:
    """Whether pip may not install into this Python, so websockify has to come from the system's packages."""
    return any(marker in websockify_reason for marker in _SYSTEM_MANAGED_MARKERS) or _externally_managed()


def os_family(path: Path | None = None) -> str:
    """'apt', 'dnf' or '' from ID and ID_LIKE in /etc/os-release, by the same rule as the setup installer."""
    try:
        text = Path(path or OS_RELEASE).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""
    values = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    tokens = (values.get("ID", "") + " " + values.get("ID_LIKE", "")).lower().split()
    for name, needles in _OS_FAMILIES:
        if any(n in t for t in tokens for n in needles):
            return name
    return ""


def install_websockify():
    """Install websockify when it is missing. Returns '' when it can be imported, else why the installation failed."""
    if _has_websockify():
        return ""
    print("websockify not found. Installing via pip...")
    pip = [sys.executable, "-m", "pip", "install", "websockify"]
    reason = _run_quiet(pip, 120)
    if reason and "No module named pip" in reason:          # a Python without pip: add pip, then try once more
        print("pip not found. Adding it with ensurepip...")
        reason = _run_quiet([sys.executable, "-m", "ensurepip", "--upgrade"], 120) or _run_quiet(pip, 120)
    if not reason:
        importlib.invalidate_caches()
        print("OK websockify installed")
    return reason


def parse_vnc_target(target: str) -> tuple[str, int]:
    """Parse '<host>:<display_or_port>' (e.g. 'eda.example.com:12' -> ('eda.example.com', 5912)).

    Display numbers 0..99 map to TCP port 5900 + display; ports 100..65535 are used directly.
    IPv6 bracket notation '[::1]:12' is supported.
    """
    raw = str(target or "").strip()
    if not raw or any(c.isspace() for c in raw) or raw.startswith("-"):
        raise ValueError("Invalid VNC target; expected <host>:<display_or_port>, e.g. eda.example.com:12")
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0 or end + 1 >= len(raw) or raw[end + 1] != ":":
            raise ValueError("IPv6 target must look like [addr]:display_or_port")
        host, num_s = raw[1:end], raw[end + 2:]
    else:
        if ":" not in raw:
            raise ValueError("Missing ':display' in VNC target (e.g. eda.example.com:12)")
        host, num_s = raw.rsplit(":", 1)
    host = host.strip()
    if not host or host.startswith("-"):
        raise ValueError("Invalid VNC host")
    val = int(num_s.strip())
    if 0 <= val <= 99:
        port = 5900 + val
    elif 100 <= val <= 65535:
        port = val
    else:
        raise ValueError("Display must be 0..99 or TCP port 100..65535")
    return host, port


def candidate_novnc_dirs(script_file: str | None = None) -> list[Path]:
    """Ordered search locations for an existing noVNC-1.5.0 folder."""
    dirs: list[Path] = [Path.cwd() / f"noVNC-{NOVNC_VERSION}"]
    sf = Path(script_file or __file__).resolve()
    # Check ancestors (e.g. <project>/<agent skills dir>/vnc-connect/setup_vnc.py -> <project>/noVNC-1.5.0)
    for anc in (sf.parent, *sf.parents):
        cand = anc / f"noVNC-{NOVNC_VERSION}"
        if cand not in dirs:
            dirs.append(cand)
        if len(dirs) >= 6:
            break
    tk_file = Path.home() / ".virtuoso-bridge" / "toolkit_dir.txt"
    if tk_file.is_file():
        try:
            tk = Path(tk_file.read_text(encoding="utf-8", errors="replace").strip())
            if tk.is_dir():
                dirs.append(tk / f"noVNC-{NOVNC_VERSION}")
        except OSError:
            pass
    dirs.append(Path.home() / ".virtuoso-bridge" / f"noVNC-{NOVNC_VERSION}")
    return dirs


_novnc_error = ""       # why the last automatic noVNC download failed


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "virtuoso-bridge-novnc-setup/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out_f:
        shutil.copyfileobj(resp, out_f)


def content_digest(zf: zipfile.ZipFile) -> str:
    """SHA-256 of the contents of an archive: independent of file order, compression and time stamps."""
    total = hashlib.sha256()
    for name in sorted(i.filename for i in zf.infolist() if not i.is_dir()):
        total.update(name.encode("utf-8") + b"\0" + hashlib.sha256(zf.read(name)).hexdigest().encode("ascii") + b"\n")
    return total.hexdigest()


def _safe_extract_zip(zf: zipfile.ZipFile, dest: Path) -> None:
    dest_res = dest.resolve()
    for member in zf.infolist():
        target_path = (dest_res / member.filename).resolve()
        if dest_res != target_path and dest_res not in target_path.parents:
            raise ValueError(f"Unsafe zip member path: {member.filename}")
    zf.extractall(dest_res)


def resolve_or_install_novnc(*, auto_install: bool = True, install_root: Path | None = None) -> Path | None:
    """Locate an existing noVNC folder or automatically download noVNC v1.5.0 into ~/.virtuoso-bridge/."""
    global _novnc_error
    _novnc_error = ""
    for d in candidate_novnc_dirs():
        if (d / "vnc.html").is_file():
            return d
    if not auto_install:
        return None

    target_root = (install_root or (Path.home() / ".virtuoso-bridge")).resolve()
    target_dir = target_root / f"noVNC-{NOVNC_VERSION}"
    if (target_dir / "vnc.html").is_file():
        return target_dir

    print(f"noVNC not found locally; auto-installing noVNC v{NOVNC_VERSION} to {target_dir} ...")
    target_root.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="novnc_dl_", dir=str(target_root)))
    try:
        zip_path = tmp_dir / "novnc.zip"
        _download(NOVNC_ARCHIVE_URL, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            got = content_digest(zf)
            if got != NOVNC_CONTENT_SHA256:         # damaged, incomplete or altered: never unpack it
                raise RuntimeError(f"the downloaded archive is not the noVNC {NOVNC_VERSION} release "
                                   f"(content SHA-256 {got[:16]}..., expected {NOVNC_CONTENT_SHA256[:16]}...)")
            _safe_extract_zip(zf, tmp_dir)
        extracted = tmp_dir / f"noVNC-{NOVNC_VERSION}"
        if not (extracted / "vnc.html").is_file():
            raise RuntimeError("Downloaded archive did not contain vnc.html")
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        shutil.move(str(extracted), str(target_dir))
        print(f"OK noVNC installed at {target_dir}")
        return target_dir
    except Exception as exc:
        _novnc_error = f"{type(exc).__name__}: {exc}"
        print(f"FAIL automatic noVNC download failed: {exc}")
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def report_missing(websockify_reason: str, novnc_ok: bool) -> int:
    """Automatic installation was tried and failed: print exactly what is missing and how the user can add it."""
    target_dir = Path.home() / ".virtuoso-bridge" / f"noVNC-{NOVNC_VERSION}"
    items = []
    if websockify_reason and system_managed(websockify_reason):
        command = _SYSTEM_PACKAGE.get(os_family())
        items.append([
            "Python package `websockify`",
            f"tried: {sys.executable} -m pip install websockify",
            f"error: {websockify_reason}",
            "fix:   this Python is managed by the system's package manager (PEP 668), so pip may not install into it.",
            f"       Install the system package: {command}" if command
            else "       Install websockify with your system package manager.",
            "       This setup never runs sudo itself.",
        ])
    elif websockify_reason:
        items.append([
            "Python package `websockify`",
            f"tried: {sys.executable} -m pip install websockify",
            f"error: {websockify_reason}",
            "fix:   run that command where the internet (or your package mirror / proxy) is reachable. Without internet here:",
            "       on another PC `pip download websockify -d wheels`, copy the folder, then",
            f"       {sys.executable} -m pip install --no-index --find-links wheels websockify",
        ])
    if not novnc_ok:
        items.append([
            f"noVNC {NOVNC_VERSION} web files",
            f"tried: download {NOVNC_ARCHIVE_URL}",
            f"error: {_novnc_error or 'vnc.html not found after the download'}",
            "fix:   download that zip with a browser and extract it so that this file exists:",
            f"       {target_dir / 'vnc.html'}",
        ])
    print(f"VNC_SETUP_MISSING {len(items)} item(s). Automatic installation failed; nothing was started.")
    for k, lines in enumerate(items, 1):
        print(f"  {k}. {lines[0]}")
        for ln in lines[1:]:
            print(f"     {ln}")
    print("Show this list to the user and wait. Do not run this command again until the user says it is fixed.")
    return 2


def check_novnc(web_dir):
    """Check noVNC files exist"""
    vnc_html = os.path.join(str(web_dir), "vnc.html")
    return os.path.isfile(vnc_html)


def proxy_command(remote_ip, vnc_port, web_port, web_dir):
    remote_ip = str(remote_ip).strip()
    if not remote_ip or remote_ip.startswith("-") or any(c.isspace() for c in remote_ip):
        raise ValueError("Invalid remote host.")
    vnc_port, web_port = int(vnc_port), int(web_port)
    if not 1 <= vnc_port <= 65535 or not 1 <= web_port <= 65535:
        raise ValueError("VNC and proxy ports must be in 1..65535.")
    target = f"[{remote_ip}]" if ":" in remote_ip and not remote_ip.startswith("[") else remote_ip
    # Do NOT pass '--' to websockify: optparse treats extra positional tokens as wrap_cmd and looks for rebind.so on Windows!
    return [
        sys.executable, "-m", "websockify", f"--web={web_dir}",
        f"127.0.0.1:{web_port}", f"{target}:{vnc_port}",
    ]


def browser_address(web_port, *, autoconnect: bool = False):
    base = f"http://127.0.0.1:{int(web_port)}/vnc.html"
    return f"{base}?autoconnect=true&resize=scale" if autoconnect else base


def is_novnc_http_ready(web_port: int, timeout: float = 1.0) -> bool:
    url = browser_address(web_port, autoconnect=False)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", 200) < 400
    except Exception:
        return False


def ensure_background_proxy(remote_ip: str, vnc_port: int, web_port: int, web_dir: str | Path) -> int:
    """Non-blocking background starter for OpenCode: reuses active proxy or spawns detached websockify."""
    ui_url = browser_address(web_port, autoconnect=True)
    if is_novnc_http_ready(web_port):
        print(f"NOVNC_READY {ui_url} (existing listener on 127.0.0.1:{web_port})")
        return 0

    cmd = proxy_command(remote_ip, vnc_port, web_port, str(web_dir))
    popen_kw: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        popen_kw["creationflags"] = flags
    else:
        popen_kw["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kw)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            print(f"FAIL websockify exited early with code {proc.returncode}")
            return 1
        if is_novnc_http_ready(web_port, timeout=0.5):
            print(f"NOVNC_READY {ui_url} (pid={proc.pid}, target={remote_ip}:{vnc_port})")
            print("NOTE: Enter the VNC password ONLY inside the noVNC browser screen; never store it in AGENTS.md or chat.")
            return 0
        time.sleep(0.2)

    # Check raw TCP socket as fallback
    try:
        with socket.create_connection(("127.0.0.1", int(web_port)), timeout=1.0):
            print(f"NOVNC_READY {ui_url} (pid={proc.pid}, target={remote_ip}:{vnc_port})")
            return 0
    except OSError:
        print("FAIL timed out waiting for local noVNC proxy on 127.0.0.1:" + str(web_port))
        return 1


def get_vnc_details():
    """Interactive prompt when run directly in a user terminal."""
    raw = input("\nRemote VNC endpoint (e.g., eda.example.com:12 or eda.example.com:5912): ").strip()
    if ":" in raw:
        host, port = parse_vnc_target(raw)
    else:
        host = raw
        if not host:
            sys.exit("ERROR: Remote host is required")
        disp = input("VNC display or TCP port (e.g., 12 or 5912): ").strip()
        host, port = parse_vnc_target(f"{host}:{disp}")
    web_port = input("Local web proxy port (default: 6080): ").strip() or "6080"
    return host, str(port), web_port


def start_proxy(remote_ip, vnc_port, web_port, web_dir, open_browser=True):
    """Foreground proxy runner for manual terminal invocation."""
    cmd = proxy_command(remote_ip, vnc_port, web_port, web_dir)
    browser_url = browser_address(web_port, autoconnect=True)
    process = subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    print(f"Proxy PID: {process.pid}")
    print(f"noVNC URL: {browser_url}")
    if open_browser:
        try:
            webbrowser.open(browser_url)
        except Exception:
            pass
    print("Enter the VNC password ONLY inside the noVNC dialog (never in CLI or files). Press Ctrl+C to stop.")
    try:
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return 130


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Auto-install & launch loopback noVNC + websockify proxy (enter VNC password only inside noVNC web UI)"
    )
    ap.add_argument("--target", help="Remote VNC endpoint '<host>:<display_or_port>' (e.g. eda.example.com:12)")
    ap.add_argument("--host", help="Remote VNC server host or IP")
    ap.add_argument("--display", type=int, help="Remote VNC display number 0..99 (maps to port 5900 + display)")
    ap.add_argument("--port", type=int, help="Remote VNC TCP port (e.g. 5912 for display :12)")
    ap.add_argument("--web-port", type=int, default=6080, help="Local loopback HTTP port for noVNC (default: 6080)")
    ap.add_argument("--no-browser", action="store_true", help="Do not launch external OS browser (use OpenCode in-app browser)")
    ap.add_argument("--ensure", action="store_true", help="Auto-install missing pieces, start detached in background if needed, verify HTTP 200, and return immediately. "
                         "Exit code 2 with a VNC_SETUP_MISSING list when something could not be installed")
    args = ap.parse_args(argv)

    remote_ip = None
    vnc_port = None
    if args.target:
        remote_ip, vnc_port = parse_vnc_target(args.target)
    elif args.host and args.display is not None:
        remote_ip, vnc_port = parse_vnc_target(f"{args.host}:{args.display}")
    elif args.host and args.port is not None:
        remote_ip, vnc_port = args.host, args.port

    if not (remote_ip and vnc_port):
        if args.ensure or not sys.stdin.isatty() or not sys.stdout.isatty():
            sys.exit("Pass --target <host:display> (or --host and --port/--display) for non-interactive launch.")
        remote_ip, p_str, wp_str = get_vnc_details()
        vnc_port, web_port = int(p_str), int(wp_str)
    else:
        web_port = int(args.web_port)

    if not check_python():
        sys.exit(1)
    # Install whatever is missing without asking. Both parts are tried, so that one list names everything that failed.
    websockify_reason = install_websockify()
    web_dir = resolve_or_install_novnc(auto_install=True)
    novnc_ok = bool(web_dir) and check_novnc(web_dir)
    if websockify_reason or not novnc_ok:
        return report_missing(websockify_reason, novnc_ok)

    if args.ensure:
        return ensure_background_proxy(remote_ip, int(vnc_port), int(web_port), web_dir)
    return start_proxy(remote_ip, int(vnc_port), int(web_port), str(web_dir), open_browser=not args.no_browser)


if __name__ == "__main__":
    sys.exit(main())
