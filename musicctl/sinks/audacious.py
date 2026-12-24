"""Audacious: `.audpl` files plus the `order` index in `~/.config/audacious/playlists/`."""

from __future__ import annotations

import logging
import os
import subprocess
import zlib
from pathlib import Path
from urllib.parse import quote

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.models import PlaylistEntry
from ..formats.uri import to_uri
from ..platform.files import remove
from ..platform.programs import find_program
from ..platform.reading import read_if_there
from .base import SINKS, options

log = logging.getLogger("musicctl")

DEFAULT_DIR = "~/.config/audacious/playlists"
ID_BASE = 5000
"""The ids of musicctl start here, away from Audacious' own (1000, 1001...)."""
ID_SPAN = 90000


def playlist_id(name: str) -> int:
    """Stable Audacious playlist id for `name` (same name -> same file every time)."""
    return ID_BASE + zlib.crc32(name.encode("utf-8")) % ID_SPAN


def render_audpl(name: str, entries: list[PlaylistEntry], root: Path) -> str:
    """`.audpl` text: `title=` header then `uri=`/`title=`/`length=` (ms) per track, URL-encoded."""
    lines = [f"title={quote(name)}"]
    for e in entries:
        lines.append(f"uri={to_uri(os.path.normpath(root / e.path_str))}")
        lines.append(f"title={quote(e.label)}")
        if e.duration:
            lines.append(f"length={e.duration * 1000}")
    return "\n".join(lines) + "\n"


def _running() -> bool:
    pgrep = find_program("pgrep")
    if pgrep is None:
        return False
    return subprocess.run([pgrep, "-x", "audacious"], capture_output=True, check=False).returncode == 0


class AudaciousSink:
    """Opt-in: Audacious rewrites its playlist files on exit, so changes apply while it is closed."""

    name = "audacious"
    description = "Audacious playlists (.audpl; applied when Audacious is closed)"

    def _dir(self, cfg: MusicConfig) -> Path:
        return Path(str(options(cfg, "audacious").get("dir", DEFAULT_DIR))).expanduser()

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default (enable with `[sinks.audacious] enabled = true`)."""
        return False

    def _set_order(self, cfg: MusicConfig, pid: int, present: bool) -> None:
        order_file = self._dir(cfg) / "order"
        ids = (read_if_there(order_file) or "").split()
        ids = [i for i in ids if i != str(pid)] + ([str(pid)] if present else [])
        atomic_write_text(order_file, " ".join(ids) + "\n")

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Write `<id>.audpl` and list it in `order`."""
        if dry_run:
            return
        pid = playlist_id(playlist)
        atomic_write_text(self._dir(cfg) / f"{pid}.audpl", render_audpl(playlist, entries, cfg.playlists_dir))
        self._set_order(cfg, pid, present=True)

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """False (with a warning) while Audacious runs, since it would overwrite the files on exit."""
        if dry_run:
            return False
        if _running():
            log.warning(
                "Audacious is running: close it to load updated playlists (it overwrites them on exit)."
            )
            return False
        return True

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the `.audpl` and its `order` entry."""
        if dry_run:
            return
        pid = playlist_id(playlist)
        remove(self._dir(cfg) / f"{pid}.audpl", missing_ok=True)
        self._set_order(cfg, pid, present=False)


SINKS.register("audacious", AudaciousSink())
