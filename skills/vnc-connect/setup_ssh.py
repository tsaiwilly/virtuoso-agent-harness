#!/usr/bin/env python3
"""Open native SSH in the user's own terminal. Never collect credentials."""

import argparse
import re
import shutil
import subprocess
import sys


def ssh_args(ssh, host, user, port, legacy, version):
    if not re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9.:-]*|:[0-9A-Fa-f:]+)", host):
        raise ValueError("Invalid SSH host.")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", user):
        raise ValueError("Invalid SSH user.")
    if not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port.")
    args = [ssh, "-p", str(port), "-o", "StrictHostKeyChecking=ask"]
    if legacy:
        keyword = "PubkeyAcceptedAlgorithms" if version >= (8, 5) else "PubkeyAcceptedKeyTypes"
        for option in ("HostKeyAlgorithms=+ssh-rsa", f"{keyword}=+ssh-rsa",
                       "KexAlgorithms=+diffie-hellman-group1-sha1", "Ciphers=+aes128-cbc"):
            args.extend(["-o", option])
    return args + [f"{user}@{host}"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", action="store_true", help="opt in to legacy algorithms for this host only")
    flags = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.exit(2, "Open a terminal yourself and run this script there. Do not run it through an AI agent.\n")
    ssh = shutil.which("ssh")
    if ssh is None:
        parser.exit(2, "Install OpenSSH first.\n")
    try:
        host = input("SSH host: ").strip()
        user = input("SSH username: ").strip()
        port = int(input("SSH port [22]: ").strip() or "22")
        version = (0, 0)
        if flags.legacy:
            probe = subprocess.run([ssh, "-V"], capture_output=True, text=True, timeout=5)
            match = re.search(r"OpenSSH(?:_for_Windows)?_(\d+)\.(\d+)", probe.stdout + probe.stderr)
            if match:
                version = tuple(map(int, match.groups()))
        args = ssh_args(ssh, host, user, port, flags.legacy, version)
        print("Legacy algorithms enabled for this connection." if flags.legacy else "Standard algorithms enabled.")
        print("On the first connection, compare SSH's displayed host key fingerprint with the administrator's value before approving.")
        return subprocess.run(args).returncode
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    sys.exit(main())
