"""Filesystem primitives: atomic writes and hard/symbolic links."""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from pathlib import Path, PurePath

from ..platform.files import remove, replace
from ..platform.links import symlink
from ..platform.writing import atomic_write_bytes, atomic_write_text

__all__ = [
    "LINK_MODES",
    "atomic_write_bytes",
    "atomic_write_text",
    "ensure_link",
    "file_named",
    "keep_added_time",
    "leads_to",
    "link_or_copy",
    "on_another_computer",
    "relative_path",
]

log = logging.getLogger("musicctl")

LINK_MODES = ("hardlink", "symlink")
NO_LINKS = "m3u"
"""The link mode of playlists that are only files."""


def ensure_link(src: Path, dst: Path, link_mode: str, dry_run: bool = False) -> bool:
    """
    Make `dst` a hardlink or relative symlink to `src` (no-op for other modes or dry runs).

    Falls back to a symlink when a hardlink is impossible (e.g. different filesystems).

    Returns:
        Whether the link is there.
    """
    if link_mode not in LINK_MODES or dry_run:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if link_mode == "hardlink" and not dst.is_symlink():
            if dst.stat().st_ino == src.stat().st_ino:
                return True
        elif link_mode == "symlink" and dst.is_symlink():
            if os.readlink(dst) == os.path.relpath(src, dst.parent):
                return True
        remove(dst)

    if link_mode == "hardlink":
        try:
            os.link(src, dst)
            return True
        except OSError as exc:
            log.debug("Hardlink %s -> %s failed (%s); using a symlink", dst, src, exc)
    return symlink(src, dst)


def is_gone(path: Path) -> bool:
    """Whether there is no such file. A link that leads to nothing is there: its disk may only be unplugged."""
    return not path.is_file() and not path.is_symlink()


def relative_path(path: Path | str, folder: Path) -> str:
    """`path` as it is written in a playlist in `folder`: with `/`, and whole when it is on another drive."""
    try:
        return os.path.relpath(path, folder).replace(os.sep, "/")
    except ValueError:
        return str(path).replace(os.sep, "/")


def link_or_copy(src: Path, dst: Path) -> None:
    """
    Hardlink `src` to `dst`, copying instead when they are on different filesystems.

    An interrupted copy has another name, so that it does not look like the file.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError as exc:
        log.debug("Hardlink %s -> %s failed (%s); copying", src, dst, exc)
        tmp = dst.with_name(f".{dst.name}.tmp")
        shutil.copy2(src, tmp)
        replace(tmp, dst)


def file_named(text: str | Path) -> Path | None:
    """The file that somebody names; None when there is none, also for a text that can be no name of a file."""
    path = Path(os.path.expanduser(text))
    try:
        return path if path.is_file() else None
    except (OSError, ValueError):
        return None


def leads_to(path: Path, endings: Collection[str]) -> Path | None:
    """
    The file itself when `path` is a link, as `library add --link` makes them, else `path`.

    None when there is none, or when its own name has none of `endings`: "song.mp3" may lead to a private file.
    """
    try:
        file = path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return file if file.suffix.lower() in endings else None


def on_another_computer(path: PurePath) -> bool:
    r"""
    Whether Windows logs in to another computer to look at it, as at `\\host\share\song.mp3`.

    A path that somebody else wrote must not be looked at then: that computer would get the login of the user.
    """
    return path.drive.startswith("\\\\")


def remove_empty(folder: Path) -> bool:
    """Delete `folder` if nothing is in it; returns whether it is gone."""
    try:
        folder.rmdir()
    except FileNotFoundError:
        return True
    except OSError as exc:
        log.debug("%s stays: %s", folder, exc)
        return False
    return True


@contextmanager
def keep_added_time(path: Path) -> Iterator[None]:
    """
    Restore the mtime of `path` (when it was "added") after a write, plus 1 ms.

    The extra millisecond makes caches keyed by mtime read the file again.
    """
    before = path.stat()
    try:
        yield
    finally:
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000))
