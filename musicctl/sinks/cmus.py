"""cmus: one plain playlist file per playlist in `~/.config/cmus/playlists/` (absolute paths)."""

from __future__ import annotations

import os
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.models import PlaylistEntry
from ..platform.files import remove
from .base import SINKS, options

DEFAULT_DIR = "~/.config/cmus/playlists"


def playlists_dir(cfg: MusicConfig) -> Path:
    """`[sinks.cmus] dir`, default `~/.config/cmus/playlists`."""
    return Path(str(options(cfg, "cmus").get("dir", DEFAULT_DIR))).expanduser()


class CmusSink:
    """Writes cmus playlist files; cmus loads them at startup (view 3)."""

    name = "cmus"
    description = "cmus playlists (~/.config/cmus/playlists)"

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """On when cmus has a config directory."""
        return playlists_dir(cfg).parent.is_dir()

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Write absolute track paths, one per line."""
        if dry_run:
            return
        lines = [os.path.normpath(cfg.playlists_dir / e.path_str) for e in entries]
        atomic_write_text(playlists_dir(cfg) / playlist, "\n".join(lines) + ("\n" if lines else ""))

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Nothing to signal: cmus reads playlist files when it starts."""
        return not dry_run

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the cmus playlist file."""
        if not dry_run:
            remove(playlists_dir(cfg) / playlist, missing_ok=True)


SINKS.register("cmus", CmusSink())
