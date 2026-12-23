"""What the properties of an MPRIS player say about its song."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit


@dataclass(frozen=True)
class BusTrack:
    """The track in a player's properties; unknown values are empty or 0."""

    artist: str
    title: str
    album: str
    path: str
    track_id: str
    microseconds: int


def read_track(props: dict[str, Any]) -> BusTrack:
    """The track MPRIS player properties describe."""
    meta = {k: v.get("data") for k, v in props.get("Metadata", {}).get("data", {}).items()}
    artist = meta.get("xesam:artist") or ""
    if isinstance(artist, list):
        artist = ", ".join(a for a in artist if a)
    address = str(meta.get("xesam:url") or "")
    url = urlsplit(address)
    path = unquote(url.path) if url.scheme == "file" else ""
    if address.startswith("/"):  # cliamp sends a plain path
        path = address
    return BusTrack(
        str(artist),
        str(meta.get("xesam:title") or ""),
        str(meta.get("xesam:album") or ""),
        path,
        str(meta.get("mpris:trackid") or ""),
        int(meta.get("mpris:length") or 0),
    )


def names_of(artist: str, title: str, path: str, tracks_dir: Path) -> tuple[str, str]:
    """Artist and title; when a tag is missing, both from the name of a file in `Tracks/`."""
    if not (artist and title) and path and (tracks_dir / Path(path).name).is_file():
        artist, _, title = Path(path).stem.partition(" - ")
    return artist, title
