"""
The video that a file was downloaded from: yt-dlp and spotDL write its address into the tags.

`<state_dir>/video_addresses.json` keeps what was read, as long as size and time of a file stay the same.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import mutagen
from mutagen import MutagenError
from mutagen.id3 import ID3

from ..core.fsutil import atomic_write_text
from ..platform.reading import read_if_there

log = logging.getLogger("musicctl")

FILENAME = "video_addresses.json"
WATCH_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
SHORT_HOST = "youtu.be"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
FIELDS = ("purl", "comment")
"""Where the address stands: yt-dlp writes both, spotDL the comment."""
ALSO = {"purl": ("----:com.apple.iTunes:purl",), "comment": ("\xa9cmt", "description")}
"""Other names of these: in MP4, and that of ffmpeg for a comment in Opus, Ogg and FLAC."""


def video_id_of(text: str) -> str:
    """The id in `text` if that is the address of one video and nothing else, else ""."""
    try:
        url = urlsplit(text.strip())
    except ValueError:
        return ""
    if url.scheme not in ("http", "https"):
        return ""
    if url.netloc in WATCH_HOSTS and url.path == "/watch":
        found = parse_qs(url.query).get("v", [""])[0]
    else:
        found = url.path.removeprefix("/") if url.netloc == SHORT_HOST else ""
    return found if VIDEO_ID.fullmatch(found) else ""


def _texts(tags: Any, field: str) -> Iterator[str]:
    """All that the tags of a file have in `field`, whatever its format."""
    if isinstance(tags, ID3):
        frames = tags.getall("TXXX")  # type: ignore[no-untyped-call]
        found = [frame for frame in frames if frame.desc.casefold() == field]
        if field == "comment":
            found = [*tags.getall("COMM"), *found]  # type: ignore[no-untyped-call]
        yield from (str(text) for frame in found for text in frame.text)
        return
    for key in (field, *ALSO[field]):
        try:
            values = tags.get(key) or []
        except (KeyError, ValueError):  # not a key that this format can have
            continue
        yield from (v.decode(errors="replace") if isinstance(v, bytes) else str(v) for v in values)


def read_video_id(path: Path) -> str:
    """The id of the video that `path` was downloaded from ("" when its tags do not say)."""
    try:
        # Only the tags: finding out the length of an MP3 takes more reading.
        is_mp3 = path.suffix.lower() == ".mp3"
        tags: Any = ID3(path) if is_mp3 else getattr(mutagen.File(path), "tags", None)  # type: ignore[no-untyped-call]
    except (MutagenError, OSError) as exc:
        log.debug("Cannot read tags of %s: %s", path.name, exc)
        return ""
    if tags is None:
        return ""
    return next(
        (found for field in FIELDS for text in _texts(tags, field) if (found := video_id_of(text))), ""
    )


class VideoAddresses:
    """The ids of `read_video_id`, by file name. Only files that are asked for are read."""

    def __init__(self, state_dir: Path) -> None:
        self._path = state_dir / FILENAME
        self._known: dict[str, list[Any]] = {}
        self._changed = False
        if (text := read_if_there(self._path)) is not None:
            try:
                self._known = dict(json.loads(text))
            except (ValueError, TypeError) as exc:
                log.warning("Rebuilding unreadable %s: %s", self._path, exc)

    def get(self, path: Path) -> str:
        """The id for a file ("": it has none, or is not there)."""
        try:
            st = path.stat()
        except OSError:
            return ""
        stamp = [st.st_size, st.st_mtime_ns]
        known = self._known.get(path.name)
        if not known or known[:2] != stamp:
            known = self._known[path.name] = [*stamp, read_video_id(path)]
            self._changed = True
        return str(known[2])

    def save(self) -> None:
        """Keep what was read."""
        if self._changed:
            atomic_write_text(self._path, json.dumps(self._known, ensure_ascii=False))
            self._changed = False
