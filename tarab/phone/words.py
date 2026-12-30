"""The lyrics of a song: as text, and with the time of each line."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..lyrics.files import FileLyrics, read
from ..services.collections import same
from ..smart.context import Candidate
from .answers import Data
from .asked import Asked
from .attachment import attach
from .files import attached
from .refusal import Refusal

NO_LANGUAGE = "xxx"
"""What the API wants when nobody knows it."""


def _of(asked: Asked, song: Candidate) -> FileLyrics:
    attached(asked, song.filename)
    return read(asked.library.app.cfg.tracks_dir / song.filename, _read_lrc)


def _read_lrc(path: Path) -> str | None:
    """None also when it is a link to something else."""
    try:
        file = attach(path, (".lrc",), "")
    except Refusal:
        return None
    return b"".join(file.parts(0, file.size)).decode("utf-8", "replace")


def by_name(asked: Asked) -> Data:
    """`getLyrics`: of the first song with this artist and title."""
    artist, title = same(asked.params.get("artist")), same(asked.params.get("title"))
    found = (
        s
        for s in asked.library.now().songs.values()
        if title and same(s.title) == title and (not artist or same(s.artist) == artist)
    )
    song = next(found, None)
    if song is None:
        return {"lyrics": {}}
    lyrics = _of(asked, song)
    text = "\n".join(line.text for line in lyrics.lines) or lyrics.plain
    return {"lyrics": {"artist": song.artist, "title": song.title, "value": text} if text else {}}


def by_id(asked: Asked) -> Data:
    """`getLyricsBySongId`"""
    song = asked.library.now().song(asked.params.need("id"))
    lyrics = _of(asked, song)
    lines: list[dict[str, Any]] = [{"start": line.ms, "value": line.text} for line in lyrics.lines]
    lines = lines or [{"value": line} for line in lyrics.plain.strip().splitlines()]
    about = {
        "displayArtist": song.artist,
        "displayTitle": song.title,
        "lang": NO_LANGUAGE,
        "offset": 0,
        "synced": bool(lyrics.lines),
        "line": lines,
    }
    return {"lyricsList": {"structuredLyrics": [about] if lines else []}}
