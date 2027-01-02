"""
The queue is the playlist of the mpv that Tarab started: read it, add to it, change it.

A change is worked out in `place.py`; `_apply` then moves, loads and removes entries so that the song
that plays never stops.
"""

from __future__ import annotations

import logging
import re
import tempfile
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..core.models import PlaylistEntry
from ..errors import TarabError, UsageError
from ..platform import files
from ..platform.reading import read_text
from . import last_played, place
from .control import LOCK_FILENAME, MpvControl, Status, find, pause_others, settled
from .control.players import on_bus
from .place import Draw, Place, Shuffle, Song, Source, Where, arranged, m3u
from .player import started_players, way_to_mpv

log = logging.getLogger("tarab")

DATA = "user-data/musicctl"
UNDO = "undo.json"
CHANGES = {"jump": "N", "remove": "N...", "move": "N... TO", "clear": "", "undo": ""}
"""What can be done with the queue, and the values for it. N is a position, or an id of a song."""


@dataclass(frozen=True)
class Listing:
    """
    The queue at one moment.

    Attributes:
        prefix: What the ids of its songs begin with outside this module.
        turns: See `Place.turns`.
    """

    place: Place
    prefix: str
    turns: Mapping[int, int]


def _mpv(cfg: MusicConfig) -> MpvControl | None:
    """The mpv with the queue (None: nothing plays). Raises `TarabError` for another player."""
    started = [p for p in started_players(cfg) if not p.preview]
    if mpv := next((p for p in started if p.player == "mpv"), None):
        return MpvControl(cfg, mpv)
    if started or ((found := find(cfg)) and found[1].state != "stopped" and not found[1].preview):
        raise TarabError("The queue needs mpv.", action=way_to_mpv())
    return None


def _needed(cfg: MusicConfig) -> MpvControl:
    control = _mpv(cfg)
    if control is None:
        raise TarabError("Nothing is playing.")
    return control


def _read(control: MpvControl) -> Place:
    """The list as mpv has it."""
    entries, data = control.ask(("get_property", "playlist"), ("get_property", DATA))
    songs = tuple(
        Song(int(e["id"]), e["filename"], e.get("title") or Path(e["filename"]).stem) for e in entries
    )
    if not songs:
        raise TarabError("Nothing is playing.")
    position = next((i for i, e in enumerate(entries, 1) if e.get("current")), 1)
    return Place(songs, position, **last_played.modes_of(data))


def _apply(control: MpvControl, before: Place, after: Place) -> None:
    """Make mpv's playlist `after`; it is `before` now."""
    known = {song.id for song in before.songs}
    ids = [song.id for song in before.songs]
    new = [song for song in after.songs if song.id not in known]
    real = dict(zip((s.id for s in new), _load(control, new) if new else [], strict=True))
    ids += real.values()
    wanted = [real.get(song.id, song.id) for song in after.songs]
    kept = set(wanted)
    gone = [i for i, ident in enumerate(ids) if ident not in kept]
    ids = [ident for ident in ids if ident in kept]
    commands: list[tuple[object, ...]] = [("playlist-remove", i) for i in reversed(gone)]
    commands += _moves(ids, wanted)
    data = {
        "order": [real.get(i, i) for i in after.order],
        "added": {str(real.get(i, i)): where for i, where in after.added.items()},
        "shuffle": after.shuffle,
        "source": asdict(after.source) if after.source else None,
    }
    control.ask(*commands, ("set_property", DATA, data))


def _load(control: MpvControl, songs: Sequence[Song]) -> list[int]:
    """
    Append songs to mpv's playlist; returns their ids.

    A list, because then mpv knows the names, and any number of songs is one command.
    """
    with tempfile.NamedTemporaryFile(
        "w", suffix=".m3u8", dir=control.started.folder, encoding="utf-8"
    ) as file:
        file.write(m3u(songs))
        file.flush()
        _loaded, entries = control.ask(("loadlist", file.name, "append"), ("get_property", "playlist"))
    return [int(entry["id"]) for entry in entries[-len(songs) :]]


def _moves(ids: list[int], wanted: Sequence[int]) -> list[tuple[object, ...]]:
    """
    The commands that bring `ids` into the `wanted` order.

    When only one song is in the way, that one goes down, instead of all others up. mpv moves a song to before
    the entry that is named.
    """
    ids = list(ids)
    commands: list[tuple[object, ...]] = []
    for i, ident in enumerate(wanted):
        while ids[i] != ident:
            if ids[i + 1] == ident:
                start, end = i, wanted.index(ids[i], i)
            else:
                start, end = ids.index(ident, i), i
            ids.insert(end, ids.pop(start))
            commands.append(("playlist-move", start, end + (end > start)))
    return commands


def _change(control: MpvControl, work: Callable[[Place], Place], undo: bool = True) -> None:
    """Replace the list by what `work` makes of it."""
    with library_lock(control.cfg.state_dir, filename=LOCK_FILENAME):
        before = _read(control)
        after = work(before)
        _apply(control, before, after)
        file = control.started.folder / UNDO
        if undo:
            atomic_write_text(file, last_played.dumps(before))
        else:
            files.remove(file, missing_ok=True)


def read(cfg: MusicConfig) -> Listing | None:
    """The queue (None: nothing plays)."""
    control = _mpv(cfg)
    if control is None:
        return None
    place = _read(control)
    return Listing(place, f"{control.pid}-", place.turns(again=control.status().repeat == "all"))


def files_in_players(cfg: MusicConfig) -> set[str]:
    """The files that play or wait in a player. Raises `TarabError` when one runs that does not tell its list."""
    started, found = started_players(cfg), set()
    for player in started:
        if player.player != "mpv":
            raise TarabError(f"{player.player} does not tell what waits in it.")
        found |= {song.file for song in _read(MpvControl(cfg, player)).songs}
    for control in on_bus(cfg, "", started):
        if control.status().state != "stopped":
            raise TarabError(f"{control.name} does not tell what waits in it.")
    return found


def shuffle_queue(control: MpvControl, mode: Shuffle, draw: Draw) -> None:
    """Bring the songs into the order of `mode`, around the one that plays."""
    _change(control, lambda now: arranged(now, mode, draw), undo=False)


def add(cfg: MusicConfig, entries: Sequence[PlaylistEntry], where: Where) -> bool:
    """Put songs into the queue. Returns False when nothing plays, so that there is none."""
    control = _mpv(cfg)
    if control is None:
        return False
    _change(control, lambda now: place.insert(now, entries, where))
    return True


def rename_source(cfg: MusicConfig, old: Source, new: Source) -> None:
    """
    What plays, or played last, may come from `old`, which is `new` now.

    An mpv that does not answer is a warning: whatever was renamed has its new name already.
    """
    last_played.rename_source(cfg.state_dir, old, new)
    for started in started_players(cfg):
        if started.player != "mpv":
            continue
        control = MpvControl(cfg, started)
        try:
            if control.status().source == old:
                control.ask(("set_property", f"{DATA}/source", asdict(new)))
        except TarabError as exc:
            log.warning("What plays keeps the name “%s”: %s", old.name, exc)


def _ident(control: MpvControl, now: Place, text: str) -> int:
    """
    The id of the song that `text` means: a position, or an id as `read` gives them.

    Raises:
        UsageError: If there is no such song (any more).
    """
    if found := re.fullmatch(r"(\d+)-(\d+)", text):
        ident = int(found[2])
        if int(found[1]) != control.pid or ident not in {song.id for song in now.songs}:
            raise UsageError("That song is not in the queue any more.")
        return ident
    if not text.isdecimal() or not 1 <= int(text) <= len(now.songs):
        raise UsageError(f"There is no song {text} in the queue.")
    return now.songs[int(text) - 1].id


def remove(cfg: MusicConfig, songs: Collection[str]) -> Status:
    """Take songs out. Raises `UsageError` for one that plays or is not there."""
    control = _needed(cfg)
    _change(control, lambda now: place.remove(now, {_ident(control, now, text) for text in songs}))
    return control.status()


def move(cfg: MusicConfig, songs: Collection[str], position: int) -> Status:
    """Put songs together at `position`, in the order they have. Raises `UsageError` if one of these does not exist."""
    control = _needed(cfg)
    _change(control, lambda now: place.move(now, {_ident(control, now, text) for text in songs}, position))
    return control.status()


def clear(cfg: MusicConfig) -> Status:
    """Take out all that comes after the present song."""
    control = _needed(cfg)
    _change(control, place.clear)
    return control.status()


def undo(cfg: MusicConfig) -> Status:
    """Take the last change back (again: do it again). Raises `TarabError` if there is none."""
    control = _needed(cfg)
    try:
        before = last_played.loads(read_text(control.started.folder / UNDO))
    except FileNotFoundError:
        raise TarabError("There is no change of the queue to undo.") from None
    _change(control, lambda now: place.restored(now, before))
    return control.status()


def jump(cfg: MusicConfig, song: str) -> Status:
    """Play a song of the queue. Raises `UsageError` if it is not there."""
    control = _needed(cfg)
    before = control.status()
    now = _read(control)
    ident = _ident(control, now, song)
    control.ask(("playlist-play-index", now.at(ident) - 1), ("set_property", "pause", False))
    after = settled(control, "jump", before)
    if before.state != "playing":
        pause_others(cfg, {control.pid})
    return after
