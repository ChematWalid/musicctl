"""What the chapters have in common: the plays of the year, resolved to songs, and how they are ranked."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import Any

from ...smart.context import EvalContext

GAP_DAYS = 30
"""A longer time without any play is not silence: nothing was recorded then."""
TOP = 5
FEW_PLAYS = 20
"""With less, a chapter about habits would be chance."""


@dataclass(frozen=True)
class Song:
    """A song that was played, whether the library has it or not.

    Attributes:
        key: The same for every play of the song.
        file: In the library (None: it is not there).
        artists: Keys of `Review.artist_names`; every one of them counts.
        album / album_artist / genre / year: "" and 0 when not known.
    """

    key: str
    artist: str
    title: str
    file: str | None = None
    artists: tuple[str, ...] = ()
    album: str = ""
    album_artist: str = ""
    genre: str = ""
    year: int = 0

    def __str__(self) -> str:
        return f"“{self.title}” by {self.artist}" if self.artist else f"“{self.title}”"


@dataclass(frozen=True)
class Listen:
    """One play.

    Attributes:
        at: In local time.
        day: The local date of `at`.
        seconds: How long it was heard (None: not known).
        source: See `history.Play`.
    """

    at: datetime
    day: date
    song: Song
    seconds: int | None
    estimated: bool = False
    player: str = ""
    source: str = ""


@dataclass
class Tally:
    """What was counted for one song, artist, day..."""

    plays: int = 0
    seconds: int = 0
    listens: list[Listen] = field(default_factory=list)


@dataclass(frozen=True)
class Chapter:
    """One page of the review.

    Attributes:
        headline: The sentence that a large card shows.
        data: The numbers; what is in there is described in docs/GUIDE.md.
        files: Songs of the library whose covers fit, the best one first.
        note: What is estimated or not known, for people ("" when there is nothing to say).
    """

    title: str
    headline: str
    data: dict[str, Any]
    files: list[str] = field(default_factory=list)
    note: str = ""


@dataclass(frozen=True)
class Review:
    """The plays that a chapter gets.

    Attributes:
        now: In local time.
        listens: Those of the year, oldest first.
        before: Those of all years before, oldest first.
        artist_names: Key -> name as people write it.
        ctx: The library.
    """

    year: int
    now: datetime
    listens: list[Listen]
    before: list[Listen]
    artist_names: dict[str, str]
    ctx: EvalContext

    @property
    def since(self) -> date | None:
        """The day in this year on which the record begins, if nothing was recorded before."""
        return begins(self.listens, self.before)

    @cached_property
    def songs(self) -> list[tuple[Song, Tally]]:
        """Those of the year, the most played first."""
        return top_songs(self.listens)

    @cached_property
    def artists(self) -> list[tuple[str, Tally]]:
        """The keys of those of the year, the most played first."""
        return top_artists(self.listens)

    @cached_property
    def cover(self) -> list[str]:
        """The most played song of the library, for a chapter about all plays."""
        return [song.file for song, _ in self.songs if song.file][:1]

    def last_year(self) -> list[Listen]:
        """
        The year before, to compare with: only as far as this one has come, and only if it was all recorded.
        """
        year = self.year - 1
        listens = [x for x in self.before if x.at.year == year]
        if not listens or begins(listens, [x for x in self.before if x.at.year < year]):
            return []
        if self.year < self.now.year:
            return listens
        until = _in_year(self.now)
        return [x for x in listens if _in_year(x.at) <= until]


def _in_year(at: datetime) -> tuple[int, ...]:
    return at.month, at.day, at.hour, at.minute, at.second


def begins(listens: Sequence[Listen], before: Sequence[Listen]) -> date | None:
    """The day of the first of `listens`, if that is not New Year and no play was in the weeks before it."""
    if not listens or (first := listens[0].day).timetuple().tm_yday == 1:
        return None
    return None if before and first - before[-1].day <= timedelta(GAP_DAYS) else first


def tally[K](listens: Iterable[Listen], keys: Callable[[Listen], Iterable[K]]) -> dict[K, Tally]:
    """What was played for each key; a play may have several."""
    found: dict[K, Tally] = {}
    for listen in listens:
        for key in keys(listen):
            it = found.get(key)
            if it is None:
                it = found[key] = Tally()
            it.plays += 1
            it.seconds += listen.seconds or 0
            it.listens.append(listen)
    return found


def ranked[K](found: dict[K, Tally]) -> list[tuple[K, Tally]]:
    """By plays, then by time, then as they came."""
    return sorted(found.items(), key=lambda item: (-item[1].plays, -item[1].seconds))


def top_songs(listens: Iterable[Listen]) -> list[tuple[Song, Tally]]:
    """The songs of `listens`, the most played first."""
    return [(it.listens[-1].song, it) for _, it in ranked(tally(listens, lambda x: (x.song.key,)))]


def top_artists(listens: Iterable[Listen]) -> list[tuple[str, Tally]]:
    """The keys of the artists of `listens`, the most played first."""
    return ranked(tally(listens, lambda x: x.song.artists))


def cover_of(listens: Iterable[Listen]) -> str | None:
    """The most played song of the library among `listens`."""
    return next((song.file for song, _ in top_songs(listens) if song.file), None)


def files_of(rows: Iterable[dict[str, Any]]) -> list[str]:
    """The covers of `rows`, each once."""
    return list(dict.fromkeys(row["file"] for row in rows if row["file"]))


def song_row(song: Song, it: Tally) -> dict[str, Any]:
    """A song in the data of a chapter."""
    return {
        "artist": song.artist,
        "title": song.title,
        "file": song.file,
        "plays": it.plays,
        "seconds": it.seconds,
    }


def artist_row(review: Review, key: str, it: Tally) -> dict[str, Any]:
    """An artist in the data of a chapter; without a `file` the library has none of their songs."""
    return {
        "name": review.artist_names[key],
        "file": cover_of(it.listens),
        "plays": it.plays,
        "seconds": it.seconds,
    }


def day_text(day: date) -> str:
    """`8 December`."""
    return f"{day.day} {day:%B}"


def estimate_note(listens: Sequence[Listen]) -> str:
    """How much of the time of `listens` was not measured ("" when all was)."""
    share = round(100 * estimated_share(listens))
    unknown = sum(x.seconds is None for x in listens)
    parts = (
        [f"{share or 'Less than 1'}% of the time is estimated."] if any(x.estimated for x in listens) else []
    )
    if unknown:
        parts.append(f"The time of {unknown} of {len(listens)} plays is not known and not counted.")
    return " ".join(parts)


def estimated_share(listens: Iterable[Listen]) -> float:
    """The part of the time that was not measured, from 0 to 1."""
    estimated = total = 0
    for listen in listens:
        total += listen.seconds or 0
        estimated += (listen.seconds or 0) if listen.estimated else 0
    return estimated / total if total else 0.0


def since_note(review: Review) -> str:
    """From when there are plays, if that is not the beginning of the year."""
    return f"Plays are known since {day_text(review.since)}." if review.since else ""


def notes(*texts: str) -> str:
    """The `texts` that say something, as one."""
    return " ".join(filter(None, texts))
