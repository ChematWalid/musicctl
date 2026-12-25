"""Replacing and deleting files, and who may read them."""

from __future__ import annotations

import ctypes
import errno
import os
import shlex
import shutil
import stat
import sys
from pathlib import Path

from ...errors import UnreadableError

HERE, TRADE_PLACES = -100, 2
"""`AT_FDCWD` and `RENAME_EXCHANGE` of Linux."""


def read_bytes(path: Path) -> bytes:
    """What is in a file. Raises `FileNotFoundError`, or `UnreadableError` for any other reason."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise UnreadableError(path, exc) from exc


def open_itself(path: Path) -> int:
    """A descriptor to read `path`; an `OSError` if it is a link. It does not wait for the writer of a pipe."""
    return os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)


def replace(source: Path, target: Path) -> None:
    """Rename `source` to `target`, which it replaces."""
    source.replace(target)


def trade(one: Path, other: Path) -> bool:
    """Let two folders trade places in one step, so that neither is ever missing. False where that cannot be done."""
    at_once = getattr(ctypes.CDLL(None), "renameat2", None)
    if at_once is None:
        return False
    return bool(at_once(HERE, os.fsencode(one), HERE, os.fsencode(other), TRADE_PLACES) == 0)


def remove(path: Path, missing_ok: bool = False) -> None:
    """Delete a file."""
    path.unlink(missing_ok=missing_ok)


def remove_tree(folder: Path, ignore_errors: bool = False) -> None:
    """Delete a folder with all that is in it."""
    shutil.rmtree(folder, ignore_errors=ignore_errors)


def move(source: Path, target: Path) -> None:
    """Move a file, also to another file system."""
    shutil.move(source, target)


def set_mode(descriptor: int, mode: int) -> None:
    """Give an open file these permissions."""
    os.fchmod(descriptor, mode)


def can_change(folder: Path) -> bool:
    """Whether this user may add and delete files in `folder`."""
    return os.access(folder, os.W_OK | os.X_OK)


def others_can_read(path: Path) -> bool:
    """Whether other users can read `path`."""
    return bool(path.stat().st_mode & (stat.S_IRGRP | stat.S_IROTH))


def others_have_rights(path: Path) -> bool:
    """Whether other users can do anything with `path`."""
    return bool(path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO))


def make_private_folder(folder: Path) -> bool:
    """Create `folder` so that only this user can enter it. False when it belongs to somebody else."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.geteuid():
        return False
    folder.chmod(0o700)
    return True


def untrusted(path: Path) -> str:
    """
    Why another user could change or replace `path` ("" when none can). Root is trusted.

    In a sticky directory such as /tmp, others cannot replace what is ours.
    """
    for start in dict.fromkeys((path, path.resolve())):
        for p in (start, *start.parents):
            info = p.stat()
            if info.st_uid not in (0, os.geteuid()):
                return f"{p} belongs to another user"
            sticky = info.st_mode & stat.S_ISVTX and p not in (start, start.parent)
            if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH) and not sticky:
                return f"{p} is writable by other users (run: chmod go-w {shlex.quote(str(p))})"
    return ""


def settle(descriptor: int) -> None:
    """Write an open file to its drive, and forget it, so that reading it asks the drive."""
    os.fsync(descriptor)
    if sys.platform != "darwin":
        os.posix_fadvise(descriptor, 0, 0, os.POSIX_FADV_DONTNEED)


def settle_folder(folder: Path) -> None:
    """Write the names in `folder` to its drive. Some file systems cannot, and need not: they have no journal."""
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
            raise
    finally:
        os.close(descriptor)


def settle_rename(source: Path, target: Path) -> None:
    """`replace`, for a name that has to last: here `settle_folder` or `settle_all` see to that, for many at once."""
    replace(source, target)


def settle_all(*files: Path) -> None:
    """Write everything to the drives, also the names of new files; on Windows only `files`."""
    os.sync()
