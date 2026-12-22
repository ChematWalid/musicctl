"""
Which list played last, and how far: `<state_dir>/last_played.json`, for `play --resume`.

mpv writes it itself, through `last_played.lua`: it is the only one that is there when a song ends and
nobody else runs. For other players it is written when musicctl looks at them.
"""

from __future__ import annotations

import json
import logging
import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..core.models import PlaylistEntry
from ..errors import UsageError
from ..formats.m3u import M3U
from ..ui.plural import count

log = logging.getLogger("musicctl")

FILENAME = "last_played.json"
SCRIPT = Path(__file__).with_suffix(".lua")


@dataclass(frozen=True)
class Place:
    """A place in a list.

    Attributes:
        text: M3U text with absolute paths, in the order it plays.
        position: Of the song, from 1.
        seconds: Into the song.
    """

    text: str
    position: int = 1
    seconds: float = 0.0

    def songs(self) -> list[PlaylistEntry]:
        """The entries of the list."""
        return M3U.loads(self.text)

    def rest(self) -> str:
        """The list from the song on, for players that cannot begin in the middle."""
        return M3U.dumps(self.songs()[self.position - 1 :]) if self.position > 1 else self.text


def place_in(songs: Sequence[PlaylistEntry], start: int | None, shuffle: bool = False) -> Place:
    """
    The `start`-th of `songs` (default: the first one).

    Args:
        shuffle: In random order, after the song `start` if that is given.

    Raises:
        UsageError: If there is no such song.
    """
    if start is not None and not 1 <= start <= len(songs):
        raise UsageError(f"There is no song {start} to start with: the list has {count(len(songs), 'song')}.")
    order = list(songs)
    if shuffle:
        first = [order.pop(start - 1)] if start else []
        random.shuffle(order)
        order, start = first + order, 1
    return Place(M3U.dumps(order), start or 1)


def save(state_dir: Path, place: Place) -> None:
    """Keep `place`. A file that cannot be written is a warning: the music goes on."""
    try:
        atomic_write_text(state_dir / FILENAME, json.dumps(asdict(place)))
    except OSError as exc:
        log.warning("Where the music stopped is not saved: %s", exc)


def _load(state_dir: Path) -> Place | None:
    path = state_dir / FILENAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Place(str(data["text"]), int(data["position"]), max(0.0, float(data["seconds"])))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, LookupError, OverflowError) as exc:
        log.warning("Ignoring %s: %s", path, exc)
    return None


def note(state_dir: Path, file: str | None, seconds: float | None) -> None:
    """The song `file` of the last list plays now, or has just stopped."""
    place = _load(state_dir)
    names = [song.filename for song in place.songs()] if place else []
    if place is None or file not in names:
        return
    # The same song may be there twice: take the first one from the last known place on.
    before = place.position - 1
    index = names.index(file, before) if file in names[before:] else names.index(file)
    save(state_dir, replace(place, position=index + 1, seconds=seconds or 0.0))


def resumable(state_dir: Path) -> Place | None:
    """Where to go on, without the files that are gone (None: nowhere)."""
    place = _load(state_dir)
    if place is None:
        return None
    songs = place.songs()
    there = [i for i, s in enumerate(songs, 1) if "://" in s.path_str or Path(s.path_str).is_file()]
    if not there:
        return None
    position = next((i for i in there if i >= place.position), there[0])
    text = M3U.dumps([songs[i - 1] for i in there])
    return Place(text, there.index(position) + 1, place.seconds if position == place.position else 0.0)
