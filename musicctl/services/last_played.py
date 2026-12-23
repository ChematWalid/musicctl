"""
Which list played last, and how far: `<state_dir>/last_played.json`, for `play --resume`.

mpv writes it itself, through `last_played.lua`: it knows its playlist best, and is the only one that
is there when a song ends and nobody else runs. For other players it is written when musicctl looks at them.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from ..core.fsutil import atomic_write_text
from ..errors import UnreadableError
from ..platform.reading import read_text
from .place import SHUFFLES, SOURCE_KINDS, Place, Song, Source, Where

log = logging.getLogger("musicctl")

FILENAME = "last_played.json"
UNFINISHED = ".mpv.tmp"
"""What `last_played.lua` adds to the name of the file that it writes first."""
READ_SECONDS = 0.2
READ_AGAIN_SECONDS = 0.02
SCRIPT = Path(__file__).with_suffix(".lua")


def modes_of(data: Mapping[str, Any]) -> dict[str, Any]:
    """The fields of a `Place` that mpv itself has no place for, from JSON. Lua writes an empty list as `{}`."""
    added: dict[int, Where] = {
        int(ident): "next" if where == "next" else "queue"
        for ident, where in dict(data["added"] or {}).items()
    }
    return {
        "order": tuple(int(ident) for ident in data["order"] or []),
        "added": added,
        "shuffle": data["shuffle"] if data["shuffle"] in SHUFFLES else "off",
        "source": source_of(data.get("source")),
    }


def source_of(data: Any) -> Source | None:
    """
    A `Source` from JSON. What a newer musicctl wrote is None.

    An older musicctl knew only playlists, and wrote a text.
    """
    if isinstance(data, str):
        return Source("playlist", data) if data else None
    if not data or data["kind"] not in SOURCE_KINDS:
        return None
    artist = data.get("artist")
    return Source(data["kind"], str(data.get("name") or ""), None if artist is None else str(artist))


def dumps(place: Place) -> str:
    """JSON text of `place`."""
    return json.dumps(asdict(place))


def loads(text: str) -> Place:
    """The reverse of `dumps`. Raises one of `ValueError`, `TypeError`, `LookupError`, `OverflowError`."""
    data = json.loads(text)
    songs = tuple(
        Song(int(s["id"]), str(s["path"]), str(s["label"]), int(s["duration"])) for s in data["songs"]
    )
    position = min(max(1, int(data["position"])), len(songs))
    if not songs:
        raise ValueError("no songs")
    return Place(songs, position, max(0.0, float(data["seconds"])), **modes_of(data))


def save(state_dir: Path, place: Place) -> None:
    """Keep `place`. A file that cannot be written is a warning: the music goes on."""
    try:
        atomic_write_text(state_dir / FILENAME, dumps(place))
    except OSError as exc:
        log.warning("Where the music stopped is not saved: %s", exc)


def _saved(path: Path) -> Place:
    """
    The place in `path`. Raises like `loads`, and `FileNotFoundError` when nothing has played yet.

    On Windows mpv cannot replace a file: it deletes the old one first. For a moment, or for longer if it
    is killed then, the place is only in the file that it was going to rename.

    A file that is there and cannot be read is being renamed, or only half of it is there: it is read again.
    """
    unfinished = path.with_name(path.name + UNFINISHED)
    deadline = time.monotonic() + READ_SECONDS
    while time.monotonic() < deadline:
        with suppress(FileNotFoundError):
            return loads(read_text(path))
        try:
            return loads(read_text(unfinished))
        except FileNotFoundError:
            if not path.is_file():
                raise
        except (UnreadableError, ValueError, TypeError, LookupError, OverflowError):
            time.sleep(READ_AGAIN_SECONDS)
    return loads(read_text(path))


def _load(state_dir: Path) -> Place | None:
    """
    One of another version, or a damaged one, is replaced by the next song that plays: nothing to do for
    the user.
    """
    path = state_dir / FILENAME
    try:
        return _saved(path)
    except FileNotFoundError:
        pass
    except UnreadableError as exc:
        log.warning("%s", exc)
    except (ValueError, TypeError, LookupError, OverflowError) as exc:
        log.info("Ignoring %s: %r", path, exc)
    return None


def note(state_dir: Path, file: str | None, seconds: float | None) -> None:
    """
    The song `file` of the last list plays now, or has just stopped.

    The same song may be there twice: it is the first one from the last known place on.
    """
    place = _load(state_dir)
    names = [song.file for song in place.songs] if place else []
    if place is None or file not in names:
        return
    before = place.position - 1
    index = names.index(file, before) if file in names[before:] else names.index(file)
    save(state_dir, replace(place, position=index + 1, seconds=seconds or 0.0))


def source(state_dir: Path) -> Source | None:
    """Where the songs of the last list came from."""
    place = _load(state_dir)
    return place.source if place else None


def source_of_song(state_dir: Path, file: str) -> Source | None:
    """Where the last list came from, if the song `file` is in it and was not added by hand."""
    place = _load(state_dir)
    if place is None:
        return None
    song = next((song for song in (place.current, *place.songs) if song.file == file), None)
    return place.source if song and song.id not in place.added else None


def move_songs(state_dir: Path, old: Path, new: Path) -> None:
    """The songs of the last list that were in the folder `old` are in `new` now."""
    place = _load(state_dir)
    if place and any(Path(song.path).parent == old for song in place.songs):
        songs = (
            replace(song, path=str(new / song.file)) if Path(song.path).parent == old else song
            for song in place.songs
        )
        save(state_dir, replace(place, songs=tuple(songs)))


def rename_source(state_dir: Path, old: Source, new: Source) -> None:
    """The last list came from `old`, which is `new` now."""
    place = _load(state_dir)
    if place and place.source == old:
        save(state_dir, replace(place, source=new))


def _files_in(folder: str) -> set[str]:
    try:
        with os.scandir(folder) as entries:
            return {entry.path for entry in entries if entry.is_file()}
    except OSError:
        return set()


def resumable(state_dir: Path) -> Place | None:
    """
    Where to go on, without the files that are gone (None: nowhere).

    Each folder is read once: asking for each song takes far longer.
    """
    place = _load(state_dir)
    if place is None:
        return None
    folders = {os.path.dirname(song.path) for song in place.songs}
    files = set[str]().union(*map(_files_in, folders))
    there = tuple(song for song in place.songs if "://" in song.path or song.path in files)
    if not there:
        return None
    ids = {song.id for song in there}
    now = next((song for song in place.songs[place.position - 1 :] if song.id in ids), there[0])
    seconds = place.seconds if now == place.current else 0.0
    left = replace(place, songs=there, seconds=seconds)
    return replace(left, position=left.at(now.id))
