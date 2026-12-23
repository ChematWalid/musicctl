"""
Copies of files that are proven: compared with what they were made from, before anybody relies on them.

A file has its name only once it is complete and compared; until then it is called `.musicctl-....part`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from ..errors import MusicctlError
from ..platform.files import remove, settle, settle_rename

log = logging.getLogger("musicctl")

CHUNK = 1 << 20
TRIES = 3
PART = ".part"

type Stamp = tuple[int, int, int, int]
"""Size, modification time, inode and device: the same as long as nobody changes or replaces a file."""
type Tick = Callable[[int], None]
"""Is told how many bytes were read or written; may raise to stop."""


class FileChangesError(MusicctlError):
    """A file is written by another program while it is copied."""


def no_tick(size: int) -> None:
    """Nobody wants to know."""


def stamp(path: Path) -> Stamp:
    """What identifies the present content of `path`; of a symbolic link, the link itself."""
    st = path.lstat()
    return st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev


def stands_for(copy: Path, size: int) -> bool:
    """The last look before an original of `size` bytes goes: `copy`, or what it links to, is there and not empty."""
    return copy.is_file() and (copy.stat().st_size > 0 or size == 0)


def digest(path: Path, tick: Tick = no_tick) -> bytes:
    """What stands for the content of a file."""
    found = hashlib.blake2b()
    with path.open("rb") as file:
        while chunk := file.read(CHUNK):
            found.update(chunk)
            tick(len(chunk))
    return found.digest()


def same_content(one: Path, other: Path, tick: Tick = no_tick) -> bool:
    """Whether two files have the same content, byte for byte."""
    return one.stat().st_size == other.stat().st_size and digest(one, tick) == digest(other, tick)


def _write(source: Path, part: Path, tick: Tick) -> bytes:
    """
    Copy `source` to `part`, onto the drive, and return the digest of what was read.

    The copy keeps the file time, which is the "date added".
    """
    found = hashlib.blake2b()
    with source.open("rb") as reader, part.open("xb") as writer:
        while chunk := reader.read(CHUNK):
            found.update(chunk)
            writer.write(chunk)
            tick(len(chunk))
        writer.flush()
        settle(writer.fileno())
    st = source.stat()
    os.utime(part, ns=(st.st_atime_ns, st.st_mtime_ns))
    try:
        shutil.copymode(source, part)
    except OSError as exc:
        log.debug("%s keeps other permissions: %s", part, exc)
    return found.digest()


def place(part: Path, target: Path, again: bool = False) -> None:
    """Give the finished `part` its name. Raises `FileExistsError` for a file that is there, unless `again`."""
    if not again and os.path.lexists(target):
        raise FileExistsError(f"{target} exists already.")
    settle_rename(part, target)


def copy(source: Path, target: Path, tick: Tick = no_tick, again: bool = False) -> Stamp:
    """
    Make `target` a copy of `source` that was read back and compared.

    Args:
        again: `target` may be there: it is an earlier copy.

    Returns:
        The stamp of the `source` that was compared: with another one, it is not proven any more.

    Raises:
        FileChangesError: If `source` does not stay the same for as long as it takes.
        MusicctlError: If the copy is different although `source` did not change: the drive is not to be trusted.
    """
    changed = True
    for _ in range(TRIES):
        part = target.with_name(f".musicctl-{uuid.uuid4().hex}{PART}")
        try:
            before = stamp(source)
            same = _write(source, part, tick) == digest(part, tick)
            changed = stamp(source) != before
            if same and not changed:
                place(part, target, again)
                return before
        finally:
            remove(part, missing_ok=True)
    if changed:
        raise FileChangesError(f"{source} is being changed by another program.")
    raise MusicctlError(
        f"The copy of {source} was not the same as the file: is the drive of {target} damaged?"
    )


def link(source: Path, target: Path, again: bool = False) -> Stamp:
    """
    Make `target` another name of the very same file, which proves itself.

    When both were one file already, the rename leaves the unfinished name, which goes too.
    """
    part = target.with_name(f".musicctl-{uuid.uuid4().hex}{PART}")
    try:
        os.link(source, part)
        found = stamp(part)
        place(part, target, again)
    finally:
        remove(part, missing_ok=True)
    return found
