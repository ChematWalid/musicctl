"""Codec interface and registry for playlist file formats."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from ..core.models import PlaylistEntry
from ..registry import Registry


class PlaylistCodec(Protocol):
    """Reads and writes one playlist file format.

    Attributes:
        name: Registry name (e.g. "m3u8").
        extensions: Lower-case file suffixes this codec handles (e.g. (".m3u8",)).
    """

    name: str
    extensions: tuple[str, ...]

    def read(self, path: Path) -> list[PlaylistEntry]:
        """Parse `path` into ordered entries (empty list if the file does not exist)."""
        ...

    def dumps(self, entries: list[PlaylistEntry]) -> str:
        """Serialise `entries` to the format's text representation."""
        ...


CODECS: Registry[PlaylistCodec] = Registry("playlist format", "musicctl.formats")


def codec_for_path(path: Path) -> PlaylistCodec:
    """Pick the registered codec whose extensions match `path`'s suffix."""
    suffix = path.suffix.lower()
    for _name, codec in CODECS.items():
        if suffix in codec.extensions:
            return codec
    raise ValueError(
        f"No playlist format registered for '{suffix}' files (known: {', '.join(CODECS.names())})"
    )
