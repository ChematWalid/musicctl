"""Which files in the device folder are musicctl's own, and what they were made from: `<state_dir>/device/`."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..platform.reading import read_json_if_there
from ..transcode import Profile

log = logging.getLogger("musicctl")


class ConvertedFiles:
    """`converted.json`: device file -> the source version, profile and size it was made with."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "device" / "converted.json"
        self.items: dict[str, list[str | int]] = {}
        try:
            self.items = dict(read_json_if_there(self.path, {}))
        except ValueError as exc:
            log.warning("Converting device audio again, unreadable %s: %s", self.path, exc)

    @staticmethod
    def version(src: Path, profile: Profile) -> list[str | int]:
        """Identifies the contents of `src` converted with `profile`."""
        stat = src.stat()
        return [src.name, stat.st_mtime_ns, stat.st_size, str(profile)]

    def is_current(self, src: Path, dest: Path, profile: Profile) -> bool:
        """Whether `dest` is complete and was made from this very `src` with `profile`."""
        item = self.items.get(str(dest))
        return (
            item is not None and dest.is_file() and item == [*self.version(src, profile), dest.stat().st_size]
        )

    def save(self) -> None:
        """Persist."""
        atomic_write_text(self.path, json.dumps(self.items, ensure_ascii=False, indent=0))


class CopiedFiles:
    """`copied.json`: the original files that musicctl put on the device -> when the song was changed, and its size."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "device" / "copied.json"
        self.items: dict[str, list[int]] = {}
        try:
            self.items = dict(read_json_if_there(self.path, {}))
        except ValueError as exc:
            log.warning("Songs that left the library stay on the device, unreadable %s: %s", self.path, exc)

    @staticmethod
    def version(song: Path) -> list[int]:
        """Identifies the contents of `song`."""
        return [song.stat().st_mtime_ns, song.stat().st_size]

    def is_outdated(self, song: Path, copy: Path) -> bool:
        """Whether `copy` is ours, as it was made, and `song` was changed since."""
        made = self.items.get(str(copy))
        return made is not None and made != self.version(song) and made[-1] == copy.stat().st_size

    def add(self, copies: Mapping[Path, Path]) -> None:
        """Remember the `copies` (copy -> song), and forget those that are gone."""
        there = {name: made for name, made in self.items.items() if os.path.lexists(name)}
        now = there | {str(copy): self.version(song) for copy, song in copies.items()}
        if now != self.items:
            self.items = now
            atomic_write_text(self.path, json.dumps(self.items, ensure_ascii=False, indent=0))
