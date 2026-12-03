"""OpenSSH helpers: version-aware options, ~/.ssh/config host block, key choice, passwordless checks."""
from __future__ import annotations

import base64
import hashlib
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Callable, List, NamedTuple, Optional, Tuple

from vbsetup.core import fsutil, paths
from vbsetup.core.messages import Msg, VbError

Version = Tuple[int, int]

_VERSION_RE = re.compile(r"OpenSSH(?:_for_Windows)?_(\d+)\.(\d+)")
_HOST_LINE_RE = re.compile(r"^\s*Host\s+(.+)$", re.IGNORECASE)
_SECTION_END_RE = re.compile(r"^\s*(Host|Match)\s+", re.IGNORECASE)


def parse_version(text: str) -> Version:
    m = _VERSION_RE.search(text or "")
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def openssh_version(runner, ssh: str) -> Version:
    r = runner.run([ssh, "-V"], timeout=5)
    return parse_version(r.out + "\n" + r.err)


def host_check(ver: Version) -> str:
    return "accept-new" if tuple(ver) >= (7, 6) else "yes"


def pubkey_option(ver: Version) -> str:
    return "PubkeyAcceptedAlgorithms" if tuple(ver) >= (8, 5) else "PubkeyAcceptedKeyTypes"


def legacy_options(ver: Version) -> List[str]:
    return ["-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "%s=+ssh-rsa" % pubkey_option(ver),
            "-o", "KexAlgorithms=+diffie-hellman-group1-sha1", "-o", "Ciphers=+aes128-cbc"]


def isolation_options(ver: Version) -> List[str]:
    """Options for the password connection: no proxy, shared master, local command, forwarding or helper.

    ProxyCommand=none on the command line also disables any ProxyJump from the config files,
    because the first value obtained wins and the two options exclude each other.
    """
    opts = ["-o", "ProxyCommand=none", "-o", "ControlMaster=no", "-o", "ControlPath=none",
            "-o", "PermitLocalCommand=no", "-o", "ClearAllForwardings=yes", "-o", "ForwardX11=no",
            "-o", "ForwardAgent=no"]
    if tuple(ver) >= (8, 5):
        opts += ["-o", "KnownHostsCommand=none"]
    return opts


_PROXY_LINE_RE = re.compile(r"^\s*(proxyjump|proxycommand)\s+(.*?)\s*$", re.IGNORECASE)


def uses_proxy(effective: str) -> bool:
    """True when 'ssh -G' output routes the connection through a jump host or a proxy command."""
    for line in re.split(r"[\r\n]+", effective or ""):
        m = _PROXY_LINE_RE.match(line)
        if m and m.group(2).lower() != "none":
            return True
    return False


def refuse_proxied(runner, ssh: str, host: str, port: int, user: str, pub_ref: str) -> None:
    """Fail closed: the password is only sent on a direct connection that 'ssh -G' confirms."""
    try:
        r = runner.run([ssh, "-G", "-p", str(port), "%s@%s" % (user, host)], timeout=10)
    except VbError:
        r = None
    if r is None or r.code != 0 or uses_proxy(r.out):
        raise VbError("ssh.proxy_refused", {"host": host, "pub": pub_ref})


def batch_argv(ssh: str, ver: Version, host: str, port: int, user: str) -> List[str]:
    return [ssh, "-p", str(port), "-o", "BatchMode=yes", "-o", "ForwardAgent=no",
            "-o", "StrictHostKeyChecking=%s" % host_check(ver), "-o", "ConnectTimeout=10",
            *legacy_options(ver), "%s@%s" % (user, host), "hostname"]


def check_batch(runner, ssh: str, ver: Version, host: str, port: int, user: str) -> Tuple[bool, str]:
    r = runner.run(batch_argv(ssh, ver, host, port, user), timeout=20)
    if r.code == 0:
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", r.out) if ln.strip()]
        return True, lines[-1] if lines else host
    return False, r.err if r.err else r.out


def check_plain_config(runner, ssh: str, ver: Version, host: str, port: int, user: str) -> Tuple[bool, str]:
    target = "%s@%s" % (user, host)
    effective = runner.run([ssh, "-G", target], timeout=10)
    if effective.code != 0 or not re.search(r"(?m)^port[ \t]+%d[ \t\r]*$" % int(port), effective.out):
        raise VbError("ssh.config_port_mismatch")
    r = runner.run([ssh, "-o", "BatchMode=yes", "-o", "ForwardAgent=no",
                    "-o", "StrictHostKeyChecking=%s" % host_check(ver), "-o", "ConnectTimeout=10",
                    target, "hostname"], timeout=20)
    return r.code == 0, r.err if r.err else r.out


def update_host_config(original: str, host: str, port: int, user: str, identity_ref: str, ver: Version) -> str:
    newline = "\r\n" if "\r\n" in original else "\n"
    lines = re.split(r"\r?\n", original)
    hc = host_check(ver)
    pubkey = pubkey_option(ver)

    block_start = -1
    block_end = len(lines)
    for i, line in enumerate(lines):
        t = line.strip()
        if t.startswith("#") or not t:
            continue
        m = _HOST_LINE_RE.match(line)
        if m and m.group(1).strip().lower() == host.lower():
            block_start = i
            for j in range(i + 1, len(lines)):
                t2 = lines[j].strip()
                if t2.startswith("#") or not t2:
                    continue
                if _SECTION_END_RE.match(lines[j]):
                    block_end = j
                    break
            break

    if block_start < 0:
        head = ["Host " + host, "    HostName " + host, "    Port %d" % port, "    User " + user,
                "    IdentityFile " + identity_ref, "    IdentitiesOnly yes",
                "    StrictHostKeyChecking " + hc, "    HostKeyAlgorithms +ssh-rsa",
                "    " + pubkey + " +ssh-rsa", "    KexAlgorithms +diffie-hellman-group1-sha1",
                "    Ciphers +aes128-cbc", ""]
        return newline.join(head + [original])

    flags = dict(hostkey=False, pubkey=False, kex=False, ciphers=False, identity=False, port=False, hostcheck=False)
    ic = re.IGNORECASE
    for k in range(block_start + 1, block_end):
        t = lines[k].strip()
        if t.startswith("#") or not t:
            continue
        if re.match(r"HostKeyAlgorithms\b", t, ic):
            flags["hostkey"] = True
        if re.match(r"PubkeyAccepted(Algorithms|KeyTypes)\b", t, ic):
            flags["pubkey"] = True
            if tuple(ver) < (8, 5):
                lines[k] = re.sub(r"\bPubkeyAcceptedAlgorithms\b", pubkey, lines[k], flags=ic)
        if re.match(r"KexAlgorithms\b", t, ic):
            flags["kex"] = True
        if re.match(r"Ciphers\b", t, ic):
            flags["ciphers"] = True
        if re.match(r"IdentityFile\b", t, ic):
            flags["identity"] = True
        if re.match(r"Port\b", t, ic):
            flags["port"] = True
        if re.match(r"StrictHostKeyChecking\b", t, ic):
            flags["hostcheck"] = True
            if re.match(r"StrictHostKeyChecking[\s=]+(?:no|off)\b", t, ic):
                lines[k] = "    StrictHostKeyChecking " + hc

    insert: List[str] = []
    if not flags["identity"] and identity_ref:
        insert.append("    IdentityFile " + identity_ref)
    if not flags["hostkey"]:
        insert.append("    HostKeyAlgorithms +ssh-rsa")
    if not flags["pubkey"]:
        insert.append("    " + pubkey + " +ssh-rsa")
    if not flags["kex"]:
        insert.append("    KexAlgorithms +diffie-hellman-group1-sha1")
    if not flags["ciphers"]:
        insert.append("    Ciphers +aes128-cbc")
    if not flags["port"]:
        insert.append("    Port %d" % port)
    if not flags["hostcheck"]:
        insert.append("    StrictHostKeyChecking " + hc)
    lines[block_start + 1:block_start + 1] = insert
    return newline.join(lines)


class KeyChoice(NamedTuple):
    priv: Path
    pub: Path
    identity_ref: str


def _verify_argv(keygen: str, priv: Path) -> List[str]:
    return [keygen, "-y", "-P", "", "-f", str(priv)]


def choose_key(runner, keygen: str, ssh_dir: Path) -> KeyChoice:
    ssh_dir = Path(ssh_dir)
    priv, pub = ssh_dir / "id_rsa", ssh_dir / "id_rsa.pub"
    if priv.exists() and pub.exists():
        if runner.run(_verify_argv(keygen, priv), timeout=15).code != 0:
            return KeyChoice(ssh_dir / "id_rsa_vb", ssh_dir / "id_rsa_vb.pub", "~/.ssh/id_rsa_vb")
    return KeyChoice(priv, pub, "~/.ssh/id_rsa")


def ensure_key(runner, keygen: str, choice: KeyChoice, host: str, user: str) -> bool:
    if choice.priv.exists() and choice.pub.exists():
        return False
    g = runner.run([keygen, "-t", "rsa", "-b", "3072", "-f", str(choice.priv), "-N", "",
                    "-C", "%s@%s" % (user, host)], timeout=30)
    if g.code != 0:
        raise VbError("ssh.keygen_failed", {"detail": g.err})
    v = runner.run(_verify_argv(keygen, choice.priv), timeout=15)
    if v.code != 0:
        raise VbError("ssh.keygen_failed", {"detail": v.err})
    return True


def ssh_tools() -> Tuple[Optional[str], Optional[str]]:
    return shutil.which("ssh"), shutil.which("ssh-keygen")


def _lookup_name(host: str, port: int) -> str:
    return host if int(port) == 22 else "[%s]:%d" % (host, int(port))


def known_host_pins(runner, keygen: str, known_hosts: Path, host: str, port: int) -> Tuple[str, List[str]]:
    lookup = _lookup_name(host, port)
    found = runner.run([keygen, "-F", lookup, "-f", str(known_hosts)], timeout=10)
    records: List[str] = []
    fingerprints: List[str] = []
    for line in re.split(r"[\r\n]+", found.out):
        if not line:
            continue
        if line.startswith("@"):
            raise VbError("ssh.known_hosts_marker")
        fields = line.strip().split()
        if len(fields) < 3 or line.startswith("#"):
            continue
        try:
            key = base64.b64decode(fields[2], validate=True)
        except ValueError:
            continue
        digest = base64.b64encode(hashlib.sha256(key).digest()).decode("ascii").rstrip("=")
        fingerprints.append("%s SHA256:%s" % (fields[1], digest))
        records.append("%s %s %s" % (lookup, fields[1], fields[2]))
    if found.code != 0 or not records:
        raise VbError("ssh.no_pinned_key")
    return "\n".join(records) + "\n", fingerprints


def remote_authorize_cmd(pub_text: str) -> str:
    b64 = base64.b64encode((pub_text.strip() + "\n").encode("utf-8")).decode("ascii")
    return ('sh -c \'mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh" && '
            'K=$(printf "%s" "' + b64 + '" | base64 -d) && '
            'touch "$HOME/.ssh/authorized_keys" && chmod 600 "$HOME/.ssh/authorized_keys" && '
            '(grep -qxF "$K" "$HOME/.ssh/authorized_keys" || '
            'printf "%s\\n" "$K" >> "$HOME/.ssh/authorized_keys")\'')


def _askpass_script() -> str:
    return str(Path(__file__).with_name("askpass.py").resolve())


def _is_nt() -> bool:
    return os.name == "nt"


def write_askpass(tmpdir: Path, nt: bool) -> Path:
    if nt:
        path = Path(tmpdir) / "askpass.bat"
        text = '@echo off\r\n"%VB_ASKPASS_PY%" "%VB_ASKPASS_SCRIPT%"\r\n'
    else:
        path = Path(tmpdir) / "askpass.sh"
        text = "#!/bin/sh\nexec %s %s\n" % (shlex.quote(sys.executable), shlex.quote(_askpass_script()))
    with open(path, "w", encoding="ascii" if nt else "utf-8", newline="") as fh:
        fh.write(text)
    if not nt:
        os.chmod(path, 0o700)
    return path


def upload_key(runner, ssh: str, ver: Version, host: str, port: int, user: str, password: str,
               pub_key: Path, pins: str, *, nt: Optional[bool] = None) -> None:
    is_nt = _is_nt() if nt is None else nt
    old = tuple(ver) < (8, 4)
    if old and is_nt:
        raise VbError("ssh.askpass_unsupported")
    pub_text = Path(pub_key).read_text(encoding="utf-8").strip()
    if is_nt:
        tmpdir = Path(tempfile.mkdtemp(prefix="vb-askpass-"))
    else:
        # Not /tmp: it is often mounted noexec, and the askpass wrapper must be executable.
        base = paths.vb_dir()
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmpdir = Path(tempfile.mkdtemp(prefix="vb-askpass-", dir=str(base)))
    try:
        os.chmod(tmpdir, 0o700)
        script = write_askpass(tmpdir, is_nt)
        pins_file = tmpdir / "known_hosts"
        with open(pins_file, "w", encoding="utf-8", newline="") as fh:
            fh.write(pins)
        os.chmod(pins_file, 0o600)
        env = {"VB_TEMP_ASKPASS": password, "SSH_ASKPASS": str(script), "SSH_ASKPASS_REQUIRE": "force"}
        if is_nt:
            env["VB_ASKPASS_PY"] = sys.executable
            env["VB_ASKPASS_SCRIPT"] = _askpass_script()
        if old:
            env["DISPLAY"] = os.environ.get("DISPLAY") or ":0"
        argv = [ssh, "-p", str(port), "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
                "-o", "ConnectTimeout=15", "-o", "NumberOfPasswordPrompts=1", *isolation_options(ver),
                "-o", 'UserKnownHostsFile="%s"' % str(pins_file).replace("\\", "/"),
                "-o", "GlobalKnownHostsFile=none", *legacy_options(ver),
                "%s@%s" % (user, host), remote_authorize_cmd(pub_text)]
        r = runner.run(argv, timeout=30, env=env, new_session=old)
        if r.code != 0:
            detail = r.err if r.err else r.out
            if password:
                detail = detail.replace(password, "***")
            raise VbError(Msg("ssh.upload_failed", "error", {"detail": detail}))
    finally:
        shutil.rmtree(str(tmpdir), ignore_errors=True)


class ConnectPlan(NamedTuple):
    host: str
    port: int
    user: str
    key: KeyChoice
    key_exists: bool
    config_changes: bool


def _read_text(path: Path) -> str:
    """The current ~/.ssh/config; only a missing file counts as empty, so nothing unread is replaced."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ""
    except UnicodeDecodeError:
        raise VbError("ssh.config_not_utf8", {"path": str(path)})
    except OSError as exc:
        raise VbError("ssh.config_unreadable", {"path": str(path),
                                                "detail": (exc.strerror or str(exc) or type(exc).__name__)})


def connect(runner, host: str, port: int, user: str, *, consent: Callable[[ConnectPlan], bool],
            confirm_fingerprints: Callable[[str, List[str]], bool],
            get_password: Callable[[], Optional[str]], emit: Callable[[Msg], None]) -> bool:
    ssh, keygen = ssh_tools()
    if not ssh or not keygen:
        raise VbError("prereq.missing_ssh")
    ver = openssh_version(runner, ssh)
    if ver < (7, 6):
        emit(Msg("ssh.strict_old", "warn"))
    ssh_dir = paths.ssh_dir()
    key = choose_key(runner, keygen, ssh_dir)
    cfg_path = ssh_dir / "config"
    cfg_before = _read_text(cfg_path)
    cfg_after = update_host_config(cfg_before, host, port, user, key.identity_ref, ver)
    plan = ConnectPlan(host, port, user, key, key.priv.exists() and key.pub.exists(), cfg_before != cfg_after)
    if not consent(plan):
        return False

    ssh_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ensure_key(runner, keygen, key, host, user)
    if cfg_before != cfg_after:
        backup = fsutil.write_atomic_with_backup(cfg_path, cfg_after)
        if backup:
            emit(Msg("ssh.config_updated", "ok", {"backup": str(backup)}))
        else:                           # there was no earlier file, so nothing was backed up
            emit(Msg("ssh.config_written", "ok"))

    ok, info = check_batch(runner, ssh, ver, host, port, user)
    if ok:
        plain_ok, detail = check_plain_config(runner, ssh, ver, host, port, user)
        if not plain_ok:
            raise VbError("ssh.plain_config_failed", {"detail": detail})
        emit(Msg("ssh.ready", "ok", {"info": info}))
        return True

    if ver < (8, 4) and _is_nt():
        raise VbError("ssh.askpass_unsupported")
    refuse_proxied(runner, ssh, host, port, user, key.identity_ref + ".pub")
    password = get_password()
    if not password:
        emit(Msg("ssh.need_password", "warn"))
        return False
    pins, fingerprints = known_host_pins(runner, keygen, ssh_dir / "known_hosts", host, port)
    if not confirm_fingerprints(_lookup_name(host, port), fingerprints):
        emit(Msg("ssh.fingerprint_declined", "warn"))
        return False
    upload_key(runner, ssh, ver, host, port, user, password, key.pub, pins)

    ok, info = check_batch(runner, ssh, ver, host, port, user)
    if not ok:
        raise VbError("ssh.batch_failed", {"detail": info})
    plain_ok, detail = check_plain_config(runner, ssh, ver, host, port, user)
    if not plain_ok:
        raise VbError("ssh.plain_config_failed", {"detail": detail})
    emit(Msg("ssh.ready", "ok", {"info": info}))
    return True


def test_only(runner, host: str, port: int, user: str, emit: Callable[[Msg], None]) -> bool:
    ssh, _keygen = ssh_tools()
    if not ssh:
        raise VbError("prereq.missing_ssh")
    ver = openssh_version(runner, ssh)
    ok, info = check_batch(runner, ssh, ver, host, port, user)
    if ok:
        try:
            ok, info = check_plain_config(runner, ssh, ver, host, port, user)
        except VbError as exc:
            emit(Msg(exc.msg.code, "warn", exc.msg.params))
            return False
    if ok:
        emit(Msg("ssh.ready", "ok", {"info": info}))
        return True
    emit(Msg("ssh.test_failed", "warn", {"detail": info}))
    return False
