"""Filesystem primitives: atomic writes and hard/symbolic links."""

from __future__ import annotations

import logging
import os
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("musicctl")

LINK_MODES = frozenset({"hardlink", "symlink"})


def atomic_write_text(path: Path, content: str, mode: int | None = None) -> None:
    """`atomic_write_bytes` for text (UTF-8)."""
    atomic_write_bytes(path, content.encode(), mode)


def atomic_write_bytes(path: Path, data: bytes, mode: int | None = None) -> None:
    """
    Write `data` to `path` via a temp file + rename so readers never see a partial file.

    `mode` sets the permissions; nobody else can read the file before they are set.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # One name per writer: `musicctl serve` may write the same cache from two threads.
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(
        os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else 0o600), "wb"
    ) as f:
        if mode is not None:
            os.fchmod(f.fileno(), mode)
        f.write(data)
    tmp.replace(path)


def ensure_link(src: Path, dst: Path, link_mode: str, dry_run: bool = False) -> None:
    """
    Make `dst` a hardlink or relative symlink to `src` (no-op for other modes or dry runs).

    Falls back to a symlink when a hardlink is impossible (e.g. different filesystems).
    """
    if link_mode not in LINK_MODES or dry_run:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if link_mode == "hardlink" and not dst.is_symlink():
            if dst.stat().st_ino == src.stat().st_ino:
                return
        elif link_mode == "symlink" and dst.is_symlink():
            if os.readlink(dst) == os.path.relpath(src, dst.parent):
                return
        dst.unlink()

    if link_mode == "hardlink":
        try:
            os.link(src, dst)
        except OSError as exc:
            log.debug("Hardlink %s -> %s failed (%s); using a symlink", dst, src, exc)
            os.symlink(os.path.relpath(src, dst.parent), dst)
    else:
        os.symlink(os.path.relpath(src, dst.parent), dst)


def link_or_copy(src: Path, dst: Path) -> None:
    """Hardlink `src` to `dst`, copying instead when they are on different filesystems."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError as exc:
        log.debug("Hardlink %s -> %s failed (%s); copying", src, dst, exc)
        tmp = dst.with_name(f".{dst.name}.tmp")  # an interrupted copy must not look like the file
        shutil.copy2(src, tmp)
        tmp.replace(dst)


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
