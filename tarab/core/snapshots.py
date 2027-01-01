"""Playlist snapshots for `tarab undo`: the previous contents of every changed playlist."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Collection
from pathlib import Path
from typing import Any

from ..platform.files import remove, replace
from ..platform.reading import read_json_if_there
from ..platform.writing import atomic_write_text
from .stamps import after, moment, new_stamp

log = logging.getLogger("tarab")

SNAPSHOT_DIRNAME = "snapshots"
KEEP_PER_PLAYLIST = 20
SUFFIXES = (".m3u8", ".pins.json", ".renamed.json", ".cover.json")
"""The files of one snapshot."""


class Snapshots:
    """
    `<state_dir>/snapshots/<playlist>/<timestamp>.m3u8`, newest last; at most 20 per playlist.

    An empty file means the playlist did not exist (an existing one has at least the M3U header).
    The pins of that moment are next to it in `<timestamp>.pins.json` (missing in snapshots of older
    versions). After a rename, `<timestamp>.renamed.json` says what the playlist was called. When it was deleted,
    `<timestamp>.cover.json` says which picture of its own it had.
    """

    def __init__(self, state_dir: Path) -> None:
        self.root = state_dir / SNAPSHOT_DIRNAME

    def _dir(self, playlist: str) -> Path:
        return self.root / playlist

    def take(self, playlist: str, previous: str, pins: list[dict[str, Any]]) -> Path:
        """Store `previous` (the text about to be replaced) with its `pins`, and trim old snapshots."""
        folder = self._dir(playlist)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = new_stamp(path.stem for path in self.list(playlist))
        atomic_write_text(folder / f"{stamp}.pins.json", json.dumps(pins, ensure_ascii=False))
        snapshot = folder / f"{stamp}.m3u8"
        atomic_write_text(snapshot, previous, lasting=True)
        for old in self.list(playlist)[:-KEEP_PER_PLAYLIST]:
            self.drop(old)
        return snapshot

    def rename(
        self, old: str, new: str, text: str, pins: list[dict[str, Any]], leave: Collection[str] = ()
    ) -> None:
        """
        Move the snapshots of `old` (except the timestamps in `leave`) to `new`, and add one of the rename.

        The added one remembers which snapshots an earlier playlist called `new` already had, so
        that undoing the rename can leave them there.

        The two names may differ only in case, and then be one folder.
        """
        source, target = self._dir(old), self._dir(new)
        before = [p.stem for p in self.list(new)]
        if source.is_dir() and target.is_dir() and source.samefile(target):
            replace(source, target)
        target.mkdir(parents=True, exist_ok=True)
        if source.is_dir() and not source.samefile(target):
            self._move(source, target, leave)
            if not any(source.iterdir()):
                source.rmdir()
        marker = self.take(new, text, pins).with_suffix(".renamed.json")
        atomic_write_text(marker, json.dumps({"from": old, "before": before}, ensure_ascii=False))

    def _move(self, source: Path, target: Path, leave: Collection[str]) -> None:
        """Move snapshots, in their order; one that has the time of another one in `target` gets the next."""
        taken, last = {path.name.split(".")[0] for path in target.iterdir()}, ""
        for stamp in sorted({path.name.split(".")[0] for path in source.iterdir()}.difference(leave)):
            free = max(stamp, after(last)) if last else stamp
            while free in taken:
                free = after(free)
            for suffix in SUFFIXES:
                if (source / f"{stamp}{suffix}").exists():
                    replace(source / f"{stamp}{suffix}", target / f"{free}{suffix}")
            last = free

    def renamed(self, snapshot: Path) -> tuple[str, list[str]] | None:
        """`(old name, timestamps to leave behind)` if `snapshot` was taken by a rename."""
        path = snapshot.with_suffix(".renamed.json")
        if (data := read_json_if_there(path, None)) is None:
            return None
        return str(data["from"]), list(data["before"])

    def pins(self, snapshot: Path) -> list[dict[str, Any]] | None:
        """Pins stored with `snapshot` (None if it has none on record)."""
        pins = read_json_if_there(snapshot.with_suffix(".pins.json"), None)
        return None if pins is None else list(pins)

    def keep_cover(self, snapshot: Path, image: str) -> None:
        """Note in `snapshot` which picture the playlist had."""
        atomic_write_text(snapshot.with_suffix(".cover.json"), json.dumps(image), lasting=True)

    def cover(self, snapshot: Path) -> str:
        """The picture noted in `snapshot` ("": none)."""
        return str(read_json_if_there(snapshot.with_suffix(".cover.json"), ""))

    def covers(self) -> set[str]:
        """The pictures noted in all snapshots."""
        return {str(read_json_if_there(path, "")) for path in self.root.glob("*/*.cover.json")}

    def drop(self, snapshot: Path) -> None:
        """Delete one snapshot."""
        remove(snapshot)
        for suffix in SUFFIXES[1:]:
            remove(snapshot.with_suffix(suffix), missing_ok=True)

    def names(self) -> list[str]:
        """The playlists that have snapshots, also those that are gone."""
        return [folder.name for folder in self.root.iterdir()] if self.root.is_dir() else []

    def list(self, playlist: str) -> list[Path]:
        """Snapshots of `playlist`, oldest first."""
        folder = self._dir(playlist)
        return sorted(folder.glob("*.m3u8")) if folder.is_dir() else []

    def created(self, playlist: str) -> float | None:
        """
        When `playlist` came to be, in seconds since 1970, as far as its snapshots tell.

        shortcut: only 20 are kept, so one that changed more often looks younger. To know better,
        write the time down when a playlist is created.

        An empty one says that it did not exist then: what is older was another playlist of the name.
        """
        try:
            with os.scandir(self._dir(playlist)) as entries:
                sizes = {e.name: e.stat().st_size for e in entries if e.name.endswith(".m3u8")}
        except FileNotFoundError:
            return None
        born = max((name for name, size in sizes.items() if not size), default="") or min(sizes, default="")
        if not born:
            return None
        return moment(born.removesuffix(".m3u8")).timestamp()

    def latest_changed(self) -> str | None:
        """Playlist whose most recent snapshot is the newest overall."""
        newest: tuple[str, str] | None = None
        for folder in self.root.iterdir() if self.root.is_dir() else []:
            snaps = self.list(folder.name)
            if snaps and (newest is None or snaps[-1].name > newest[0]):
                newest = (snaps[-1].name, folder.name)
        return newest[1] if newest else None
