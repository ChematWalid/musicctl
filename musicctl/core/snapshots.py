"""Playlist snapshots for `musicctl undo`: the previous contents of every changed playlist."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger("musicctl")

SNAPSHOT_DIRNAME = "snapshots"
KEEP_PER_PLAYLIST = 20


class Snapshots:
    """`<state_dir>/snapshots/<playlist>/<timestamp>.m3u8`, newest last; at most 20 per playlist."""

    def __init__(self, state_dir: Path) -> None:
        self.root = state_dir / SNAPSHOT_DIRNAME

    def _dir(self, playlist: str) -> Path:
        return self.root / playlist

    def take(self, playlist: str, previous: str) -> None:
        """Store `previous` (the text about to be replaced) and trim old snapshots."""
        folder = self._dir(playlist)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        (folder / f"{stamp}.m3u8").write_text(previous, encoding="utf-8")
        for old in self.list(playlist)[:-KEEP_PER_PLAYLIST]:
            old.unlink()

    def list(self, playlist: str) -> list[Path]:
        """Snapshots of `playlist`, oldest first."""
        folder = self._dir(playlist)
        return sorted(folder.glob("*.m3u8")) if folder.is_dir() else []

    def latest_changed(self) -> str | None:
        """Playlist whose most recent snapshot is the newest overall."""
        newest: tuple[str, str] | None = None
        for folder in self.root.iterdir() if self.root.is_dir() else []:
            snaps = self.list(folder.name)
            if snaps and (newest is None or snaps[-1].name > newest[0]):
                newest = (snaps[-1].name, folder.name)
        return newest[1] if newest else None

    def pop(self, playlist: str) -> str | None:
        """Remove and return the newest snapshot's text (None if there is none)."""
        snaps = self.list(playlist)
        if not snaps:
            return None
        text = snaps[-1].read_text(encoding="utf-8")
        snaps[-1].unlink()
        return text
