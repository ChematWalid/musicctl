"""
Reading, replacing and deleting files, and who may read them.

Windows refuses to replace or delete a file while another program has it open: a virus scanner or the
search does that for a moment. It also refuses to read one in the moment in which it is replaced.
What is in the profile of a user is private already.
"""

from __future__ import annotations

import ctypes
import errno
import os
import shutil
import stat
import sys
import time
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from ...errors import FileInUseError, UnreadableError

assert sys.platform == "win32"

WAIT_SECONDS = 2.0
POLL_SECONDS = 0.02
IN_USE = (5, 32)
"""Access denied, sharing violation."""
OTHER_DRIVE = 17
REPLACE_EXISTING, WRITE_THROUGH = 0x1, 0x8

_move_file = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
_move_file.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
_move_file.restype = wintypes.BOOL

ADD_FILE, ADD_FOLDER = 0x2, 0x4
SHARED = 0x7
OPEN_EXISTING, OPEN_FOLDER = 3, 0x02000000
INVALID_HANDLE = wintypes.HANDLE(-1).value

_open = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
_open.argtypes = [
    wintypes.LPCWSTR,
    *(wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID),
    *(wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE),
]
_open.restype = wintypes.HANDLE
_close = ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle
_close.argtypes = [wintypes.HANDLE]


def _patiently(action: Callable[[], None], path: Path) -> None:
    """Do it again as long as another program has `path` open, for up to `WAIT_SECONDS`."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        try:
            return action()
        except PermissionError as exc:
            if exc.winerror not in IN_USE:
                raise
            if time.monotonic() >= deadline:
                raise FileInUseError(
                    f"{path} cannot be changed: another program has it open, or it is write-protected."
                ) from exc
        time.sleep(POLL_SECONDS)


def read_bytes(path: Path) -> bytes:
    """
    What is in a file. Raises `FileNotFoundError`, or `UnreadableError` for any other reason.

    `open` does not tell the number that Windows has for an error, so any refusal is tried again.
    """
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise
        except OSError as exc:
            if not isinstance(exc, PermissionError) or time.monotonic() >= deadline:
                raise UnreadableError(path, exc) from exc
        time.sleep(POLL_SECONDS)


def open_itself(path: Path) -> int:
    """A descriptor to read `path`; an `OSError` if it is a link."""
    descriptor = os.open(path, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    if os.path.samestat(os.fstat(descriptor), os.lstat(path)):
        return descriptor
    os.close(descriptor)
    raise OSError(errno.ELOOP, os.strerror(errno.ELOOP))


def replace(source: Path, target: Path) -> None:
    """Rename `source` to `target`, which it replaces. Raises `FileInUseError`."""
    _patiently(lambda: os.replace(source, target), target)


def trade(one: Path, other: Path) -> bool:
    """Let two folders trade places in one step. Windows has none for that, so this is False."""
    return False


def remove(path: Path, missing_ok: bool = False) -> None:
    """Delete a file. Raises `FileInUseError`."""
    _patiently(lambda: path.unlink(missing_ok=missing_ok), path)


def remove_tree(folder: Path, ignore_errors: bool = False) -> None:
    """Delete a folder with all that is in it. Raises `FileInUseError`."""

    def again(function: Callable[..., object], name: str, exc: BaseException) -> None:
        if not isinstance(exc, PermissionError):
            raise exc
        os.chmod(name, stat.S_IWRITE)
        _patiently(lambda: (function(name), None)[1], Path(name))

    try:
        shutil.rmtree(folder, onexc=again)
    except OSError:
        if not ignore_errors:
            raise


def move(source: Path, target: Path) -> None:
    """Move a file, also to another drive. Raises `FileInUseError`."""
    try:
        replace(source, target)
    except OSError as exc:
        if exc.winerror != OTHER_DRIVE:
            raise
        shutil.copy2(source, target)
        remove(source)


def set_mode(descriptor: int, mode: int) -> None:
    """Windows has no such permissions."""


def can_change(folder: Path) -> bool:
    """
    Whether this user may add files and folders in `folder`; nothing is written to find out.

    `os.access` only looks at the read-only mark of a file. Opening the folder asks for the rights themselves.
    """
    handle = _open(str(folder), ADD_FILE | ADD_FOLDER, SHARED, None, OPEN_EXISTING, OPEN_FOLDER, None)
    if handle == INVALID_HANDLE:
        return False
    _close(handle)
    return True


def others_can_read(path: Path) -> bool:
    """Never: see above."""
    return False


def others_have_rights(path: Path) -> bool:
    """Never: see above."""
    return False


def make_private_folder(folder: Path) -> bool:
    """Create `folder`, which is in the profile of the user."""
    folder.mkdir(parents=True, exist_ok=True)
    return True


def untrusted(path: Path) -> str:
    """Nobody else can change what is in the profile of the user."""
    return ""


def settle(descriptor: int) -> None:
    """Write an open file to its drive."""
    os.fsync(descriptor)


def settle_folder(folder: Path) -> None:
    """Nothing to do: Windows cannot sync a folder, so `settle_rename` waits for each name."""


def settle_rename(source: Path, target: Path) -> None:
    """`replace`, but it returns only when the new name is on the drive. Raises `FileInUseError`."""

    def rename() -> None:
        if not _move_file(str(source), str(target), REPLACE_EXISTING | WRITE_THROUGH):
            raise ctypes.WinError(ctypes.get_last_error())

    _patiently(rename, target)


def settle_all(*files: Path) -> None:
    """
    Write `files` to their drives, with their names.

    Only an administrator may write out a whole drive. What `settle` and `settle_rename` were used for is
    there. `FlushFileBuffers` needs the right to write.
    """
    for file in files:
        with file.open("r+b") as opened:
            os.fsync(opened.fileno())
