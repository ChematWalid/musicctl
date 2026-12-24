"""What a file of the library is called, and how long it lasts."""

from __future__ import annotations

from pathlib import Path

from ..smart.tags import read_tags


def probe_audio(path: Path) -> tuple[str, int]:
    """`(Artist - Title, seconds)` as the tags say it, or else the name of the file."""
    tags = read_tags(path)
    artist = tags.artist or tags.album_artist
    return f"{artist} - {tags.title}" if artist and tags.title else path.stem, tags.duration
