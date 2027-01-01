"""The lyrics in the tags of a song, whatever its format: read, and replaced, also by what was there before."""

from __future__ import annotations

import logging
from base64 import b64decode, b64encode
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from typing import Any

from mutagen import MutagenError
from mutagen.id3 import ID3, SYLT, USLT, Frame
from mutagen.mp4 import MP4

from ..core.fsutil import keep_added_time
from ..core.tag_writing import open_tags
from ..errors import TarabError
from .lrc import LyricLine

log = logging.getLogger("tarab")

type Embedded = list[tuple[str, str]]
"""The tags with lyrics, each with what it says. Those of an MP3 are one, `FRAMES_KEY`, with all their details."""

FRAMES = ("USLT", "SYLT")
FRAMES_KEY = "ID3"
TEXT_TAGS = ("lyrics", "unsyncedlyrics", "syncedlyrics")
"""What FLAC, Ogg Vorbis and Opus call them."""
MP4_TAGS = ("\xa9lyr",)


def text_frame(text: str) -> Frame:
    """Lyrics as one text, which has the times in it when it is LRC. Players like cliamp read them there."""
    return USLT(encoding=3, lang="XXX", desc="", text=text)  # type: ignore[no-untyped-call]


def timed_frame(lines: list[LyricLine]) -> Frame:
    """Lyrics with a time for each line."""
    return SYLT(  # type: ignore[no-untyped-call]
        encoding=3, lang="XXX", format=2, type=1, desc="", text=[(line.text, line.ms) for line in lines]
    )


def packed(frames: Iterable[Frame]) -> Embedded:
    """Frames of an MP3 as they are kept."""
    tags, data = ID3(), BytesIO()  # type: ignore[no-untyped-call]
    for frame in frames:
        tags.add(frame)  # type: ignore[no-untyped-call]
    if not tags:
        return []
    tags.save(data)
    return [(FRAMES_KEY, b64encode(data.getvalue()).decode())]


def _names(tags: Any) -> tuple[str, ...]:
    return MP4_TAGS if isinstance(tags, MP4) else TEXT_TAGS


def embedded(path: Path) -> Embedded:
    """What the tags of `path` have of lyrics; nothing for a file whose tags cannot be read."""
    try:
        tags = open_tags(path)
    except TarabError as exc:
        log.debug("No lyrics in the tags of %s: %s", path.name, exc)
        return []
    if isinstance(tags, ID3):
        return packed(frame for kind in FRAMES for frame in tags.getall(kind))  # type: ignore[no-untyped-call]
    return [(name, str(text)) for name in _names(tags) if name in tags for text in tags[name]]


def with_text(before: Embedded, text: str) -> Embedded:
    """The same tag of a song that is no MP3 with another text; one that had no lyrics in its tags gets none."""
    return [(name, text) for name, _text in before[:1]]


def embed(path: Path, wanted: Embedded) -> None:
    """Make the tags of `path` have these lyrics and no others. Raises `TarabError`."""
    tags = open_tags(path)
    if isinstance(tags, ID3):
        embed_frames(path, _unpacked(wanted))
        return
    for name in _names(tags):
        if name in tags:
            del tags[name]
    for name in dict.fromkeys(name for name, _text in wanted):
        tags[name] = [text for other, text in wanted if other == name]
    _save(tags, path)


def embed_frames(path: Path, frames: Iterable[Frame]) -> None:
    """The same for an MP3, with the frames themselves."""
    tags = open_tags(path)
    for kind in FRAMES:
        tags.delall(kind)
    for frame in frames:
        tags.add(frame)
    _save(tags, path)


def _unpacked(kept: Embedded) -> list[Frame]:
    return [frame for _key, data in kept for frame in ID3(BytesIO(b64decode(data))).values()]  # type: ignore[no-untyped-call]


def _save(tags: Any, path: Path) -> None:
    try:
        with keep_added_time(path):
            tags.save(path)
    except MutagenError as exc:
        raise TarabError(f"Cannot write lyrics into {path.name}: {exc}") from exc
