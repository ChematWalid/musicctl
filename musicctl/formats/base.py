"""Interchange model and registry for playlist file formats (import/export)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Protocol, runtime_checkable

from ..registry import Registry


@dataclass(frozen=True)
class TrackRef:
    """A track as described by a playlist file: a location and/or metadata.

    Attributes:
        location: Path or URL exactly as written in the file ("" if the format has none, e.g. CSV exports).
        title: Track title.
        artist: Artist(s), comma-separated.
        album: Album name.
        duration: Seconds (0 when unknown).
    """

    location: str = ""
    title: str = ""
    artist: str = ""
    album: str = ""
    duration: int = 0

    @property
    def label(self) -> str:
        """`Artist - Title` when both are known, else whatever is available."""
        if self.artist and self.title:
            return f"{self.artist} - {self.title}"
        return self.title or self.artist or PurePath(self.location).stem

    @classmethod
    def from_label(cls, label: str, location: str = "", duration: int = 0) -> TrackRef:
        """Split an `Artist - Title` label (title only when there is no separator)."""
        artist, sep, title = label.partition(" - ")
        if not sep:
            return cls(location=location, title=label.strip(), duration=duration)
        return cls(location=location, artist=artist.strip(), title=title.strip(), duration=duration)


@runtime_checkable
class PlaylistFormat(Protocol):
    """Parses and renders one playlist file format.

    Attributes:
        name: Registry name, used by `musicctl export --format`.
        extensions: Lower-case suffixes recognised on import (first one is used on export).
        description: One-line description for help output.
    """

    name: str
    extensions: tuple[str, ...]
    description: str

    def parse(self, text: str) -> list[TrackRef]:
        """Tracks in file order."""
        ...

    def render(self, title: str, tracks: list[TrackRef]) -> str:
        """File contents for a playlist called `title`."""
        ...


FORMATS: Registry[PlaylistFormat] = Registry("playlist format", "musicctl.formats")


def format_for_path(path: Path) -> PlaylistFormat:
    """The registered format whose extensions include `path`'s suffix."""
    suffix = path.suffix.lower()
    for _name, fmt in FORMATS.items():
        if suffix in fmt.extensions:
            return fmt
    known = ", ".join(ext for _n, f in FORMATS.items() for ext in f.extensions)
    raise ValueError(f"Unsupported playlist file '{suffix}' (supported: {known})")
