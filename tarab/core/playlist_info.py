"""
What is known of whole playlists, and the orders they can be sorted in.

It counts what it is given: who asks reads the history and knows who fills which playlist
(`ops/listing.py`). The window sorts what it shows by itself (`gui/src/state/playlist_order.rs`);
`tests/golden/playlists.json` holds both to one result.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, NamedTuple, TypedDict, get_args

from .daily_names import is_daily
from .favourites import load_favourites
from .manifest import load_manifest
from .models import PlaylistEntry
from .naming import fold, sort_text
from .playlist_covers import PlaylistCovers
from .snapshots import Snapshots
from .store import PlaylistStore

FRONT = 12
"""Songs whose covers stand for a playlist."""

Kind = Literal["own", "smart", "daily", "followed"]
KINDS: tuple[Kind, ...] = get_args(Kind)


class Played(NamedTuple):
    """The plays of one song."""

    times: int
    last: float
    """In seconds since 1970."""


@dataclass(frozen=True)
class Origins:
    """Who fills playlists, other than the user.

    Attributes:
        daily: Name -> the day that its recommendations are for, as far as it is known.
        smart: Casefolded name -> the rule that fills it.
        followed: Name -> the source that a sync copies it from.
    """

    daily: Mapping[str, date] = field(default_factory=dict)
    smart: Mapping[str, str] = field(default_factory=dict)
    followed: Mapping[str, str] = field(default_factory=dict)

    def kind_of(self, name: str) -> Kind:
        """What the playlist `name` is. Every place asks here."""
        if is_daily(name):
            return "daily"
        if name.casefold() in self.smart:
            return "smart"
        return "followed" if name in self.followed else "own"


@dataclass(frozen=True)
class PlaylistInfo:
    """One playlist.

    Attributes:
        tracks: Number of entries.
        pinned: Entries that a sync keeps.
        favourite: The user keeps it at the top.
        duration: Seconds of the entries whose length is known; `untimed` is the number of the others.
        artists: Number of different artists.
        missing: Entries whose file is gone.
        updated / created: Seconds since 1970.
        source: Where a followed one comes from.
        rule: The name of the rule that fills a smart one.
        day: The day of a daily one, `2026-12-23`.
        front: The first files that are there, whose covers stand for it when it has no `cover`.
        plays / last_played: Of all its songs; None when the history was not read, or never played.
        sort_name: The name as it is compared.
        cover: The file of the picture that the user chose for it.
    """

    name: str
    tracks: int
    pinned: int
    favourite: bool
    duration: int
    untimed: int
    artists: int
    missing: int
    updated: float
    created: float
    kind: Kind
    source: str | None
    rule: str | None
    day: str | None
    front: list[str]
    plays: int | None
    last_played: float | None
    sort_name: str
    cover: str | None = None


def playlist_info(
    store: PlaylistStore, origins: Origins, played: Mapping[str, Played] | None = None
) -> list[PlaylistInfo]:
    """
    Every playlist, by name. `played` has the plays by file; without it they are not known.

    The folder is read once: asking for each entry takes far longer.
    """
    state_dir = store.cfg.state_dir
    pins, snapshots = load_manifest(state_dir), Snapshots(state_dir)
    favourites, covers = load_favourites(state_dir), PlaylistCovers(state_dir)
    files = set(os.listdir(store.cfg.tracks_dir)) if store.cfg.tracks_dir.is_dir() else set()
    found = []
    for name in store.names():
        try:
            updated = round(store.index_path(name).stat().st_mtime, 3)
        except FileNotFoundError:
            continue
        kept = pins.get(name, [])
        kind = origins.kind_of(name)
        found.append(
            PlaylistInfo(
                name=name,
                pinned=len(kept),
                favourite=name in favourites,
                updated=updated,
                created=min(updated, snapshots.created(name) or updated, _first_pin(kept) or updated),
                kind=kind,
                source=origins.followed.get(name) if kind == "followed" else None,
                rule=origins.smart.get(name.casefold()),
                day=day.isoformat() if (day := origins.daily.get(name)) else None,
                sort_name=sort_text(name),
                cover=covers.told(name),
                **_counted(store.load(name), files, played),
            )
        )
    return found


class _Counted(TypedDict):
    tracks: int
    duration: int
    untimed: int
    artists: int
    missing: int
    front: list[str]
    plays: int | None
    last_played: float | None


def _counted(entries: list[PlaylistEntry], files: set[str], played: Mapping[str, Played] | None) -> _Counted:
    """What the entries tell; `files` are those that are there."""
    songs = [e.filename for e in entries]
    there = [file for file in songs if file in files]
    plays, last_played = _plays(songs, played)
    return {
        "tracks": len(entries),
        "duration": sum(e.duration for e in entries),
        "untimed": sum(not e.duration for e in entries),
        "artists": len(_artists(entries)),
        "missing": len(entries) - len(there),
        "front": list(dict.fromkeys(there))[:FRONT],
        "plays": plays,
        "last_played": last_played,
    }


def _first_pin(pins: list[dict[str, Any]]) -> float | None:
    times = [datetime.fromisoformat(pin["added_at"]).timestamp() for pin in pins if pin.get("added_at")]
    return min(times, default=None)


def _artists(entries: Iterable[PlaylistEntry]) -> set[str]:
    """Those before the ` - ` of the labels; each of several counts."""
    credits = (e.label.partition(" - ") for e in entries)
    return {fold(name.strip()) for who, sep, _title in credits if sep for name in who.split(",")} - {""}


def _plays(files: Iterable[str], played: Mapping[str, Played] | None) -> tuple[int | None, float | None]:
    if played is None:
        return None, None
    songs = [played[file] for file in set(files) if file in played]
    return sum(song.times for song in songs), max((song.last for song in songs), default=None)


PLAYLIST_SORTERS: dict[str, tuple[Callable[[PlaylistInfo], Any], Callable[[PlaylistInfo], bool]]] = {
    "name": (lambda p: p.sort_name, lambda p: False),
    "tracks": (lambda p: p.tracks, lambda p: False),
    "duration": (lambda p: p.duration, lambda p: not p.duration),
    "plays": (lambda p: p.plays, lambda p: p.plays is None),
    "last_played": (lambda p: p.last_played, lambda p: p.last_played is None),
    "updated": (lambda p: p.updated, lambda p: False),
    "created": (lambda p: p.created, lambda p: False),
    "artists": (lambda p: p.artists, lambda p: False),
}
"""What to compare, and whether a playlist has no such value: those come last in both directions."""
BEGINS_WITH_HIGHEST = PLAYLIST_SORTERS.keys() - {"name", "duration"}
"""`duration` begins with the shortest, as for songs."""
KNOWN_FROM_HISTORY = {"plays", "last_played"}


def sort_playlists(playlists: list[PlaylistInfo], key: str, reverse: bool = False) -> None:
    """Sort in place by a `PLAYLIST_SORTERS` key. Equal ones keep their order, also in reverse."""
    value, is_empty = PLAYLIST_SORTERS[key]
    empty = [p for p in playlists if is_empty(p)]
    known = [p for p in playlists if not is_empty(p)]
    known.sort(key=value, reverse=(key in BEGINS_WITH_HIGHEST) != reverse)
    playlists[:] = known + empty
