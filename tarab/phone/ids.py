"""
What apps call a song, an album, an artist or a playlist.

An id is made from the name of what it stands for, so it is the same after every start; apps keep it. Nothing can be
read out of it, and it is only ever looked up among those of the library: no request can name a file.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from ..services.collections import album_artist_of, artists_of, same
from ..smart.context import Candidate

LENGTH = 20
BETWEEN = "\0"


def _ident(kind: str, *names: str) -> str:
    return kind + hashlib.sha256(BETWEEN.join(names).encode("utf-8", "replace")).hexdigest()[:LENGTH]


def song_id(filename: str) -> str:
    """Of the file `filename` in `Tracks/`."""
    return _ident("s", filename)


def album_id(name: str, artist: str) -> str:
    """Of an album, however it is spelled."""
    return _ident("a", same(name), same(artist))


def artist_id(name: str) -> str:
    """Of an artist, however they are spelled."""
    return _ident("r", same(name))


def playlist_id(name: str) -> str:
    """Of a playlist; one with a new name is a new one."""
    return _ident("p", name)


def cover_id(file: Path) -> str:
    """Of a picture that was chosen for a playlist; another one has another id, as apps keep what they got."""
    return _ident("c", file.name)


def album_of(song: Candidate) -> str | None:
    """The id of the album that `song` is on."""
    return album_id(song.tags.album, album_artist_of(song)) if same(song.tags.album) else None


def artist_of(song: Candidate) -> str | None:
    """The id of the first artist of `song`."""
    names = [name for name in artists_of(song) if same(name)]
    return artist_id(names[0]) if names else None
