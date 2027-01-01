"""
Who the lyrics of each song are from, and what they were before somebody changed them by hand.

It is the one place that knows what was edited or removed: whoever brings lyrics asks `Origins.refuses` first.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..core.damaged import DamagedFileError
from ..core.fsutil import atomic_write_text
from ..platform.reading import read_json_if_there
from .embedded import Embedded
from .files import read

FILENAME = "lyrics_origins.json"
HOLDS = "which lyrics you edited or removed"
LOST = "They can be replaced by others then, and your last change of them cannot be taken back."

EDITED, REMOVED = "edited", "removed"
SPEECH = "speech"
"""Whisper wrote them down by listening."""
FILE = "file"
"""They came with the song, or somebody put them beside it."""
IN_WORDS = {
    "": "No lyrics",
    EDITED: "Edited by hand",
    REMOVED: "Removed by hand",
    SPEECH: "Written down by listening (may be wrong)",
    FILE: "Came with the song",
}
"""The others are names of lyric sources."""


@dataclass(frozen=True)
class Saved:
    """
    All lyrics that a song has, as they are in the files.

    Attributes:
        origin: What is noted of them ("": nothing).
        beside: The bytes of the `.lrc` in base64, whatever its encoding (None: there is none).
        words: The `.words.lrc`, in the same way.
        tags: What the song itself has.
    """

    origin: str
    beside: str | None
    words: str | None
    tags: Embedded


@dataclass(frozen=True)
class Origin:
    """What is noted of a song; `before` is what the last change by hand replaced."""

    name: str
    before: Saved | None = None


def in_words(origin: str) -> str:
    """An answer of `Origins.of` for everybody."""
    return IN_WORDS.get(origin) or f"Found on {origin}"


def _origin(told: dict[str, Any]) -> Origin:
    before = told["before"]
    if before is not None:
        before = Saved(**before | {"tags": [(str(name), str(text)) for name, text in before["tags"]]})
    return Origin(str(told["name"]), before)


def load_origins(state_dir: Path) -> dict[str, Origin]:
    """What is noted, by the name of the song. Raises `DamagedFileError`: what was edited would be overwritten."""
    path = state_dir / FILENAME
    try:
        return {str(song): _origin(told) for song, told in read_json_if_there(path, {}).items()}
    except (ValueError, LookupError, TypeError, AttributeError) as exc:
        raise DamagedFileError(path, HOLDS, LOST, exc) from exc


class Origins:
    """`<state_dir>/lyrics_origins.json`. Who changes it holds the lock of the library, and has just read it."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / FILENAME
        self.songs = load_origins(state_dir)

    def of(self, song: Path) -> str:
        """
        Who its lyrics are from: one of `IN_WORDS`, or the name of a lyric source.

        What the files say counts more than what is noted: lyrics that are there are not removed.
        """
        lyrics, noted = read(song), self.noted(song.name)
        if lyrics.kind == "none":
            return noted if noted == REMOVED else ""
        if lyrics.machine:
            return SPEECH
        return noted if noted not in ("", REMOVED) else FILE

    def noted(self, song: str) -> str:
        """What is noted of its lyrics ("": nothing)."""
        return self.songs[song].name if song in self.songs else ""

    def refuses(self, song: Path, asked: bool = False) -> str:
        """
        Why nobody may bring other lyrics to `song` ("": they may).

        `asked`: somebody wants lyrics for this one song now, which ends that they were removed.
        """
        if self.noted(song.name) not in (EDITED, REMOVED):
            return ""
        origin = self.of(song)
        if origin == EDITED:
            return "its lyrics were edited by hand"
        return "its lyrics were removed by hand" if origin == REMOVED and not asked else ""

    def note(self, song: str, name: str, before: Saved | None = None) -> None:
        """The lyrics of `song` are from `name` now. Without `before`, what the last change by hand replaced stays."""
        known = self.songs.get(song)
        self.songs[song] = Origin(name, before or (known.before if known else None))
        self.save()

    def save(self) -> None:
        """Write it down."""
        told = {song: asdict(origin) for song, origin in self.songs.items()}
        atomic_write_text(self.path, json.dumps(told, sort_keys=True), lasting=True)
