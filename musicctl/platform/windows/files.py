"""
Replacing and deleting files, and who may read them.

Windows refuses to replace or delete a file while another program has it open: a virus scanner or the
search does that for a moment. What is in the profile of a user is private already.
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
import time
from collections.abc import Callable
from pathlib import Path

from ...errors import FileInUseError

assert sys.platform == "win32"

WAIT_SECONDS = 2.0
POLL_SECONDS = 0.02
IN_USE = (5, 32)  # access denied, sharing violation
OTHER_DRIVE = 17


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


def replace(source: Path, target: Path) -> None:
    """Rename `source` to `target`, which it replaces. Raises `FileInUseError`."""
    _patiently(lambda: os.replace(source, target), target)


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
    """Nothing to do: Windows cannot sync a folder. `os.replace` and the journal of NTFS are what there is."""


def settle_all() -> None:
    """NTFS keeps a journal of names, and only an administrator may write out a whole drive."""
