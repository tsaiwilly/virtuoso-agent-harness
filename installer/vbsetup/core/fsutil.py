"""Safe file writes: same-folder temp file, backup of the old file, no writing through links."""
from __future__ import annotations

import os
import shutil
import stat as _stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional

from vbsetup.core import paths
from vbsetup.core.messages import Msg, VbError


def _is_nt(nt: Optional[bool]) -> bool:
    return os.name == "nt" if nt is None else bool(nt)


def unique_backup_path(path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path(str(path) + ".bak-%s-%s" % (stamp, uuid.uuid4().hex[:8]))


def _is_link(lstat: Callable, p: Path, nt: bool) -> bool:
    """Whether p is a link that counts. On POSIX a link owned by root at the top of the file system is the
    system's own layout (macOS has /var, /tmp and /etc as links into /private; merged-/usr Linux has /bin and
    /lib). A deeper link counts whoever owns it, so a link root made while running the installer still counts.
    Windows reports no owner here, so every link counts there."""
    try:
        st = lstat(p)
    except (FileNotFoundError, NotADirectoryError):
        return False
    if not _stat.S_ISLNK(st.st_mode):
        return False
    system = not nt and getattr(st, "st_uid", None) == 0 and p.parent == p.parent.parent
    return not system


def _below_home(chain: List[Path], home: Path) -> Optional[List[Path]]:
    """The entries of chain strictly below home, or None when the path is not inside home."""
    for base in (Path(os.path.abspath(home)), Path(os.path.realpath(home))):
        if chain[0] == base or base in chain[0].parents:
            return [p for p in chain if base in p.parents]
    return None


def reject_linked_ancestors(path: Path, *, nt: Optional[bool] = None, home: Optional[Path] = None,
                            lstat: Optional[Callable] = None) -> None:
    """Refuse to install through a symbolic link.

    Windows: no component of the path may be a link. POSIX: inside the home folder only the
    components strictly below home are checked, because links at or above home are a normal site
    layout (for example a home folder on NFS); outside home every component is checked. On POSIX a
    link owned by root at the top of the file system never counts (see _is_link).
    """
    lstat = os.lstat if lstat is None else lstat
    is_nt = _is_nt(nt)
    path = Path(os.path.abspath(path))
    chain = [path] + list(path.parents)
    if not is_nt:
        inside = _below_home(chain, paths.home() if home is None else Path(home))
        if inside is not None:
            chain = inside
    for p in chain:
        if _is_link(lstat, p, is_nt):
            raise VbError("fs.link_refused", {"path": str(p)})


def _private_group(st_gid: Optional[int], uid: int, gid: Optional[int], user: Optional[str],
                   getpwuid: Optional[Callable], getgrgid: Optional[Callable]) -> bool:
    """Whether st_gid is the user's own private group (many Linux systems make one group per user): the
    user's primary group, named after the login, whose member list names nobody else. A failed lookup
    means no.

    Limit: only the group entry's member list is read. Another account whose primary group is this
    group is not listed there, so it is not seen; such an account has to be set up by an administrator.
    """
    if st_gid is None:
        return False
    try:
        if gid is None or user is None:
            if getpwuid is None:
                import pwd                      # POSIX only; never imported on Windows
                getpwuid = pwd.getpwuid
            entry = getpwuid(uid)
            gid = entry.pw_gid if gid is None else gid
            user = entry.pw_name if user is None else user
        if st_gid != gid:
            return False
        if getgrgid is None:
            import grp                          # POSIX only
            getgrgid = grp.getgrgid
        found = getgrgid(st_gid)
    except (ImportError, KeyError):
        return False
    return found.gr_name == user and all(member == user for member in found.gr_mem)


def reject_shared_tree(path: Path, *, nt: Optional[bool] = None, stat: Optional[Callable] = None,
                       uid: Optional[int] = None, gid: Optional[int] = None, user: Optional[str] = None,
                       getpwuid: Optional[Callable] = None, getgrgid: Optional[Callable] = None) -> None:
    """POSIX: refuse a folder that another user could change.

    The folder and every existing ancestor (as written and as resolved) must be owned by the user
    or root, and must not be world-writable unless the sticky bit is set (as on /tmp). Group write
    is refused too, unless the sticky bit is set or the group is the user's private group (see
    _private_group). gid and user are the user's primary group and login name; they, getpwuid and
    getgrgid default to the pwd and grp lookups.
    """
    if _is_nt(nt):
        return
    stat = os.stat if stat is None else stat
    me = os.getuid() if uid is None else uid
    path = Path(os.path.abspath(path))
    real = Path(os.path.realpath(path))
    seen = set()
    for p in [path, *path.parents, real, *real.parents]:
        if p in seen:
            continue
        seen.add(p)
        try:
            st = stat(p)
        except (FileNotFoundError, NotADirectoryError):
            continue
        mode = st.st_mode
        open_to_others = not mode & _stat.S_ISVTX and (
            mode & 0o002
            or mode & 0o020 and not _private_group(getattr(st, "st_gid", None), me, gid, user, getpwuid, getgrgid))
        if st.st_uid not in (me, 0) or open_to_others:
            raise VbError("fs.shared_refused", {"path": str(p)})


def make_dirs(path: Path, mode: int = 0o755) -> None:
    """Create the missing folders of path with mode (less the umask), so none of them is group-writable."""
    missing = []
    p = Path(path)
    while not p.exists() and p != p.parent:
        missing.append(p)
        p = p.parent
    for d in reversed(missing):
        try:
            os.mkdir(d, mode)
        except FileExistsError:
            pass


def new_file_mode(existing_mode: Optional[int]) -> int:
    """Permission bits for the rewritten file: the old file's bits without group/other write, else 0600."""
    if existing_mode is None:
        return 0o600
    return (existing_mode & 0o777) & ~0o022


def _make_writable(p: Path) -> None:
    """Clear the read-only state of p (the Windows read-only attribute; owner write bit elsewhere)."""
    try:
        os.chmod(p, _stat.S_IMODE(os.stat(p).st_mode) | _stat.S_IWUSR)
    except OSError:
        pass


def _discard(p: Optional[Path]) -> None:
    """Delete p if it exists, clearing a read-only state first; never raises."""
    if p is None:
        return
    try:
        if not p.exists():
            return
        _make_writable(p)
        p.unlink()
    except OSError:
        pass


def write_atomic_with_backup(path: Path, text: str, *, nt: Optional[bool] = None) -> Optional[Path]:
    """Write text through a same-folder temp file and one rename; the target path never goes missing.

    The old file is copied to a backup first. The new file keeps the old file's permission bits minus
    group/other write (0600 for a new file), whatever the umask; ssh refuses a group-writable config.
    The temp file and the backup are always writable while they exist, so a failure can delete them;
    the final mode is applied only after the replace. When the replace fails because the target is
    read-only, nothing new is left in the folder and fs.target_read_only is raised.
    """
    path = Path(path)
    if path.is_symlink():
        raise VbError(Msg("fs.link_refused", "error", {"path": str(path)}))
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing: Optional[int] = os.stat(path).st_mode
    except FileNotFoundError:
        existing = None
    mode = new_file_mode(existing)
    tmp = path.parent / (".vb-%s.tmp" % uuid.uuid4().hex)
    backup: Optional[Path] = None
    replaced = False
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(tmp, flags, 0o600), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if not _is_nt(nt):
            os.chmod(tmp, 0o600)
        if existing is not None:
            backup = unique_backup_path(path)
            shutil.copy2(path, backup)
            _make_writable(backup)
        try:
            os.replace(tmp, path)
            replaced = True
        except OSError as exc:
            _discard(backup)
            backup = None
            if existing is not None and not existing & _stat.S_IWUSR:
                raise VbError("fs.target_read_only", {"path": str(path)}) from exc
            raise
        os.chmod(path, mode)
    finally:
        if not replaced:
            _discard(tmp)
    return backup
