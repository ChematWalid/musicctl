"""Playlist snapshots for `musicctl undo`: the previous contents of every changed playlist."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("musicctl")

SNAPSHOT_DIRNAME = "snapshots"
KEEP_PER_PLAYLIST = 20


class Snapshots:
    """
    `<state_dir>/snapshots/<playlist>/<timestamp>.m3u8`, newest last; at most 20 per playlist.

    An empty file means the playlist did not exist. The pins of that moment are next to it in
    `<timestamp>.pins.json` (missing in snapshots of older versions).
    """

    def __init__(self, state_dir: Path) -> None:
        self.root = state_dir / SNAPSHOT_DIRNAME

    def _dir(self, playlist: str) -> Path:
        return self.root / playlist

    def take(self, playlist: str, previous: str, pins: list[dict[str, Any]]) -> None:
        """Store `previous` (the text about to be replaced) with its `pins`, and trim old snapshots."""
        folder = self._dir(playlist)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        (folder / f"{stamp}.pins.json").write_text(json.dumps(pins, ensure_ascii=False), encoding="utf-8")
        (folder / f"{stamp}.m3u8").write_text(previous, encoding="utf-8")
        for old in self.list(playlist)[:-KEEP_PER_PLAYLIST]:
            self.drop(old)

    def pins(self, snapshot: Path) -> list[dict[str, Any]] | None:
        """Pins stored with `snapshot` (None if it has none on record)."""
        path = snapshot.with_suffix(".pins.json")
        return list(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else None

    def drop(self, snapshot: Path) -> None:
        """Delete one snapshot."""
        snapshot.unlink()
        snapshot.with_suffix(".pins.json").unlink(missing_ok=True)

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
