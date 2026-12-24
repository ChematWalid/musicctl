"""Links besides hard links."""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

assert sys.platform == "win32"

log = logging.getLogger("musicctl")

NOT_ALLOWED = 1314
_told = False


def symlink(source: Path, link: Path) -> bool:
    """Make `link` a relative symbolic link to `source`; False when this user may not make any."""
    global _told
    try:
        os.symlink(_target(source, link), link)
    except OSError as exc:
        if exc.winerror != NOT_ALLOWED:
            raise
        if not _told:
            _told = True
            log.warning(
                "The folders of playlists stay empty: Windows cannot link files on another drive. "
                "The playlists themselves are complete."
            )
        return False
    return True


def _target(source: Path, link: Path) -> str:
    """Relative, except to another drive, to which there is no such path."""
    try:
        return os.path.relpath(source, link.parent)
    except ValueError:
        return str(source)


def can_link(source: Path, folder: Path) -> bool:
    """Whether `folder` can have links to `source`."""
    probe = folder / f".{os.getpid()}.link"
    for make in (os.link, os.symlink):
        try:
            make(source, probe)
        except OSError:
            continue
        probe.unlink()
        return True
    return False


def no_symlinks() -> str:
    """Why this user cannot make symbolic links ("": it is possible)."""
    with tempfile.TemporaryDirectory(prefix="musicctl-") as folder:
        try:
            os.symlink("song", Path(folder, "link"))
        except OSError:
            return "Windows lets only administrators make them, unless its developer mode is on"
    return ""
