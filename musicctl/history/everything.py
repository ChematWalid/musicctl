"""
Every play on this computer: what cliamp noted, what `musicctl watch` counted, what was heard on
the phone and what was imported.

One listen that two of them know is one play, and where nobody measured the time it is estimated.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from ..core.config import MusicConfig
from ..core.naming import normalize_key
from ..errors import UsageError
from . import cliamp
from .base import DEFAULT, HISTORY, Play

SKIP_SECONDS = 30
"""What was heard for less is a skip, not a play."""
SAME_SECONDS = 120
"""
Two providers that have one song begin within this time mean the same listen. A Spotify export tells only
the end and the time heard, so there a song begins later by the length of its pauses.
shortcut: a pause of more than two minutes makes one listen two, when that song was also imported.
"""
NOTED_AT_START = frozenset({cliamp.NAME})
"""Players that note a song when it starts, so also one that is skipped."""


class AllPlays:
    """The plays of every local provider."""

    name = DEFAULT
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True when one of them can be used."""
        return any(p.configured(cfg) for name, p in HISTORY.items() if p.local and name != self.name)

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Plays after `since`, oldest first, without doubles and skips."""
        providers = [p for name, p in HISTORY.items() if p.local and name != self.name]
        plays = sorted(without_doubles(p.plays(cfg) for p in providers), key=lambda p: p.played_at)
        return [p for p in with_times(plays, datetime.now(UTC)) if since is None or p.played_at > since]

    def to_scrobble(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Refused: some were sent already, and others are years old."""
        raise UsageError(
            "Only the plays of one player can be sent: choose `--from cliamp`, `--from mpris` or `--from phone`."
        )


def without_doubles(providers: Iterable[Sequence[Play]]) -> list[Play]:
    """
    The plays of all `providers`; a listen that several of them have is there once.

    Each listen has one double per provider, so a song on repeat stays several.
    """
    found: list[Play] = []
    places: defaultdict[tuple[str, int], list[int]] = defaultdict(list)
    for plays in providers:
        taken: set[int] = set()
        new: list[tuple[tuple[str, int], Play]] = []
        for play in plays:
            title = normalize_key(play.title) or play.title
            slot = int(play.played_at.timestamp()) // SAME_SECONDS
            near = (i for s in (slot - 1, slot, slot + 1) for i in places.get((title, s), ()))
            double = (
                next((i for i in near if i not in taken and _is_same(found[i], play)), None)
                if places
                else None
            )
            if double is None:
                new.append(((title, slot), play))
            else:
                taken.add(double)
                found[double] = _joined(found[double], play)
        for place, play in new:
            places[place].append(len(found))
            found.append(play)
    return found


def _artists(play: Play) -> set[str]:
    return {normalize_key(name) for name in play.artist.split(",")}


def _is_same(one: Play, other: Play) -> bool:
    """Whether two plays with one title are the same listen. Spotify names only the artist of the album."""
    if abs((one.played_at - other.played_at).total_seconds()) > SAME_SECONDS:
        return False
    return not (one.artist and other.artist) or bool(_artists(one) & _artists(other))


def _joined(one: Play, other: Play) -> Play:
    """`one` with what only `other` knows."""
    return replace(
        one,
        artist=one.artist or other.artist,
        path=one.path or other.path,
        duration=one.duration or other.duration,
        logged_at=one.logged_at or other.logged_at,
        heard=other.heard if one.heard is None else one.heard,
        source=one.source or other.source,
        album=one.album or other.album,
    )


def with_times(plays: Sequence[Play], now: datetime) -> list[Play]:
    """
    `plays` (oldest first) without skips, and with an estimate where the time heard is not known.

    That is the time until the next play, at most the length of the song. Without a length it stays unknown. A
    play that lies in the future was noted by a wrong clock.
    """
    result = []
    for i, play in enumerate(plays):
        if play.heard is not None:
            result.append(play)
            continue
        until = plays[i + 1].played_at if i + 1 < len(plays) else now
        seconds = int((until - play.played_at).total_seconds())
        if seconds < 0:
            seconds = play.duration or SKIP_SECONDS
        heard = min(play.duration, seconds) if play.duration else seconds
        if heard < SKIP_SECONDS and play.logged_at is None and play.player in NOTED_AT_START:
            continue
        result.append(replace(play, heard=heard, estimated=True) if play.duration else play)
    return result


HISTORY.register(DEFAULT, AllPlays())
