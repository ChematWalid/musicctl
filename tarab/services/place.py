"""
A list of songs and the place in it: what plays, what comes, and in which order.

Everything here is a pure function from one `Place` to the next. `queue.py` applies the result to mpv,
`last_played.py` keeps it for `play --resume`.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import takewhile
from typing import Any, Literal, get_args

from ..core.models import PlaylistEntry
from ..errors import UsageError
from ..formats.m3u import M3U
from ..ui.plural import count

Shuffle = Literal["off", "on", "smart"]
SHUFFLES: tuple[Shuffle, ...] = ("off", "on", "smart")
Where = Literal["next", "queue"]
"""Behind the songs that were added to be next, or behind all that were added."""


@dataclass(frozen=True)
class Song:
    """One entry; a song that is there twice is two of them.

    Attributes:
        id: Tells it apart in its list. In a list that plays it is mpv's own.
        path: Absolute path or URL.
        label: Usually `Artist - Title`.
        duration: Seconds, 0 when unknown.
    """

    id: int
    path: str
    label: str
    duration: int = 0

    @property
    def file(self) -> str:
        """File name."""
        return os.path.basename(self.path)


SourceKind = Literal["playlist", "library", "artist", "album", "search", "smart", "query"]
SOURCE_KINDS: tuple[SourceKind, ...] = get_args(SourceKind)
ALBUM_ARTIST = "?artist="
"""Between an album and its artist in the text of a `Source`: two albums may have one title."""


@dataclass(frozen=True)
class Source:
    """
    What the user chose to play.

    Attributes:
        name: Of the playlist, artist..., or the words of a search; "" for the library and most queries.
        artist: Of an album: "" when nobody is named, None when it is not known. None for all others.
    """

    kind: SourceKind
    name: str = ""
    artist: str | None = None

    @classmethod
    def parse(cls, text: str) -> Source:
        """
        The reverse of `str`: `playlist:Gym`, `library`, `album:Harbour?artist=Juno`.

        Raises:
            UsageError: For anything else.
        """
        word, _, name = text.partition(":")
        artist: str | None = None
        if word == "album" and ALBUM_ARTIST in name:
            name, _, artist = name.rpartition(ALBUM_ARTIST)
        kind = next((k for k in SOURCE_KINDS if k == word), None)
        wrong = bool(name) if kind == "library" else not name and kind != "query"
        if kind is None or wrong:
            raise UsageError(
                f"A source is library, or KIND:NAME with {', '.join(SOURCE_KINDS)}; not {text!r}."
            )
        return cls(kind, name, artist)

    def __str__(self) -> str:
        by = "" if self.artist is None else f"{ALBUM_ARTIST}{self.artist}"
        return f"{self.kind}:{self.name}{by}" if self.name else self.kind


type Draw = Callable[[Shuffle, Sequence[Song]], list[int]]
"""The indexes of the songs in a random order of this mode (see `shuffle.py`)."""


@dataclass(frozen=True)
class Place:
    """A list, and the song in it that plays or is to play.

    Attributes:
        songs: In the order they play.
        position: Of the song, from 1.
        seconds: Into the song.
        order: Ids in the order without shuffle; not those of `added`.
        added: Ids of the songs that the user put into the queue.
        source: Where the songs come from (None: not known).
    """

    songs: tuple[Song, ...]
    position: int = 1
    seconds: float = 0.0
    order: tuple[int, ...] = ()
    added: Mapping[int, Where] = field(default_factory=dict)
    shuffle: Shuffle = "off"
    source: Source | None = None

    @property
    def current(self) -> Song:
        """The song at the position."""
        return self.songs[self.position - 1]

    def text(self, begin: int = 1) -> str:
        """M3U text of the songs from position `begin` on."""
        return m3u(self.songs[begin - 1 :])

    def at(self, ident: int) -> int:
        """Position of the song `ident`."""
        return next(i for i, song in enumerate(self.songs, 1) if song.id == ident)

    def turns(self, again: bool) -> dict[int, int]:
        """
        When each song plays, by position: 0 is the current one, 1 the next.

        Songs that do not come are left out; with `again` the list begins again after its last song.
        """
        coming = [*range(self.position, len(self.songs) + 1), *(range(1, self.position) if again else ())]
        return {position: turn for turn, position in enumerate(coming)}

    def waiting(self) -> int:
        """How many added songs come directly after the current one."""
        after = self.songs[self.position :]
        return next((i for i, song in enumerate(after) if song.id not in self.added), len(after))


def m3u(songs: Sequence[Song]) -> str:
    """M3U text."""
    return M3U.dumps([PlaylistEntry(s.duration, s.label, s.path) for s in songs])


def songs_of(entries: Sequence[PlaylistEntry], first: int = 1) -> tuple[Song, ...]:
    """Songs with the ids `first`, `first + 1`..."""
    return tuple(Song(i, e.path_str, e.label, e.duration) for i, e in enumerate(entries, first))


def begin(
    entries: Sequence[PlaylistEntry],
    start: int | None,
    shuffle: Shuffle,
    draw: Draw,
    source: Source | None = None,
) -> Place:
    """
    A new list, from its `start`-th song on (default: the first one, or any one when shuffled).

    Raises:
        UsageError: If there is no such song.
    """
    if start is not None and not 1 <= start <= len(entries):
        raise UsageError(
            f"There is no song {start} to start with: the list has {count(len(entries), 'song')}."
        )
    songs = songs_of(entries)
    order = tuple(s.id for s in songs)
    if shuffle != "off" and start is None:
        mixed = tuple(songs[i] for i in draw(shuffle, songs))
        return Place(mixed, order=order, shuffle=shuffle, source=source)
    return arranged(Place(songs, start or 1, order=order, source=source), shuffle, draw)


def _put(place: Place, songs: Sequence[Song], **changes: Any) -> Place:
    """`place` with these songs, and the same one playing."""
    now = place.current.id
    position = next(i for i, song in enumerate(songs, 1) if song.id == now)
    return replace(place, songs=tuple(songs), position=position, **changes)


def arranged(place: Place, shuffle: Shuffle, draw: Draw) -> Place:
    """
    The songs in the order of a mode. The current one stays, and added ones still come directly after it.

    `off` brings the original order back, from the current song on. An added song has no place of its own: it
    goes on after the last one from the list.
    """
    now, before = place.current, place.songs[: place.position - 1]
    if shuffle == place.shuffle == "off":
        return place
    known = {song.id: song for song in place.songs}
    heard = [s for s in before if s.id in place.added]
    waiting = [s for s in place.songs[place.position :] if s.id in place.added]
    listed = [known[i] for i in place.order if i in known]
    if shuffle == "off":
        anchor = next((s for s in (now, *before[::-1]) if s.id not in place.added), None)
        split = listed.index(anchor) + 1 if anchor in listed else 0
        head, tail = [s for s in listed[:split] if s != now], listed[split:]
    else:
        others = [s for s in listed if s != now]
        head, tail = [], [others[i] for i in draw(shuffle, others)]
    return _put(place, [*head, *heard, now, *waiting, *tail], shuffle=shuffle)


def _reordered(place: Place) -> Place:
    """`place` after a change by hand. Without shuffle, this is the original order from now on."""
    listed = [s.id for s in place.songs if s.id not in place.added]
    if place.shuffle == "off":
        return replace(place, order=tuple(listed))
    kept = [i for i in place.order if i in set(listed)]
    known = set(kept)
    return replace(place, order=(*kept, *(i for i in listed if i not in known)))


def insert(place: Place, entries: Sequence[PlaylistEntry], where: Where) -> Place:
    """With `entries` added after the current song. Until mpv has them, their ids are negative."""
    new = songs_of(entries, -len(entries))
    ahead = place.waiting()
    if where == "next":
        kinds = [place.added[s.id] for s in place.songs[place.position : place.position + ahead]]
        ahead = next((i for i, kind in enumerate(kinds) if kind != "next"), ahead)
    cut = place.position + ahead
    songs = (*place.songs[:cut], *new, *place.songs[cut:])
    return replace(place, songs=songs, added={**place.added, **{s.id: where for s in new}})


def remove(place: Place, idents: Collection[int]) -> Place:
    """
    Without these songs.

    Raises:
        UsageError: If one of them plays now.
    """
    if place.current.id in idents:
        raise UsageError("That song plays now.", action="next_song")
    left = _put(place, [s for s in place.songs if s.id not in idents])
    return _reordered(replace(left, added={i: w for i, w in place.added.items() if i not in idents}))


def clear(place: Place) -> Place:
    """Without everything that comes after the current song."""
    return remove(place, {song.id for song in place.songs[place.position :]})


def _added_after_move(moved: Place, block: Collection[int]) -> dict[int, Where]:
    """What counts as added once `block`, whose songs stand together, is where it is in `moved`."""
    was = moved.added
    added = {ident: where for ident, where in was.items() if ident not in block}
    if moved.current.id in block and moved.current.id in was:
        added[moved.current.id] = was[moved.current.id]
    coming = [song.id for song in moved.songs[moved.position :]]
    ahead = list(takewhile(lambda ident: ident not in block, coming))
    ours = [ident for ident in coming if ident in block]
    if all(ident in added for ident in ahead):
        behind = coming[len(ahead) + len(ours) :][:1]
        joined = ours if behind and behind[0] in added else takewhile(was.__contains__, ours)
        added |= {ident: was.get(ident, "next") for ident in joined}
    return added


def move(place: Place, idents: Collection[int], position: int) -> Place:
    """
    With the songs `idents`, in the order they have, together from `position` on, or at the end if fewer fit.

    Between added songs they count as added too, and away from them no more. Right after the last added song, one
    stays what it was.

    Raises:
        UsageError: If there is no such position.
    """
    if not 1 <= position <= len(place.songs):
        raise UsageError(f"There is no position {position}: the queue has {count(len(place.songs), 'song')}.")
    rest = [song for song in place.songs if song.id not in idents]
    block = [song for song in place.songs if song.id in idents]
    moved = _put(place, [*rest[: position - 1], *block, *rest[position - 1 :]])
    return _reordered(replace(moved, added=_added_after_move(moved, idents)))


def restored(place: Place, before: Place) -> Place:
    """`before`, as far as the song that plays now in `place` allows: it stays."""
    now, ident = replace(before, seconds=place.seconds, source=place.source), place.current.id
    if ident not in {s.id for s in before.songs}:
        songs, order, added = list(before.songs), list(before.order), dict(before.added)
        songs.insert(before.position, place.current)
        if ident in place.added:
            added[ident] = place.added[ident]
        else:
            last = before.current.id
            order.insert(order.index(last) + 1 if last in order else len(order), ident)
        now = replace(now, songs=tuple(songs), order=tuple(order), added=added)
    return replace(now, position=now.at(ident))
