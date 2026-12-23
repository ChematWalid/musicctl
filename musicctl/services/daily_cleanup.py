"""Which songs of a day of recommendations may go again. It decides only, and deletes nothing."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

KEEP, DELETE = "keep", "delete"
AFTER = (KEEP, DELETE)
"""What can become of a day that was not saved; the first one when nothing is set."""
LIKED, PLAYED = "liked", "played"
SPARE = (LIKED, PLAYED)
"""Songs that stay all the same."""


@dataclass(frozen=True)
class Song:
    """
    What is known about one song of a day. None stands for "nobody can tell now".

    Attributes:
        downloaded: Whether the run of that day brought the file.
        elsewhere: Whether another playlist, or a pin of a deleted one, has it.
        liked: Whether it is among the liked songs.
        played: Whether the user listened to it: a play that counts, see `services/listening.py`.
        in_player: Whether it plays or waits in a player.
        counted: Whether anybody counted plays while the day was there; else `played` is None.
    """

    file: str
    downloaded: bool | None
    elsewhere: bool | None
    liked: bool | None
    played: bool | None
    in_player: bool | None
    counted: bool = True


def why_it_stays(song: Song, after: str, saved: bool | None, spare: Collection[str]) -> str:
    """
    Why `song` stays, for people ("" when it may go).

    Args:
        after: One of `AFTER`; anything else counts as `KEEP`.
        saved: Whether the user saved the day.
        spare: Those of `SPARE` that are set.
    """
    if after != DELETE:
        return "nothing is deleted"
    return next(
        (
            unknown if holds is None else why
            for holds, why, unknown in _reasons(song, saved, spare)
            if holds is not False
        ),
        "",
    )


type Reason = tuple[bool | None, str, str]
"""Whether it holds, and what to say when it does and when nobody can tell."""


def _reasons(song: Song, saved: bool | None, spare: Collection[str]) -> tuple[Reason, ...]:
    no_plays = "the plays cannot be read" if song.counted else "nobody counted what you listen to"
    return (
        (saved, "the day is saved", "it is not known whether the day is saved"),
        (_not(song.downloaded), "it was there before", "it is not known where it came from"),
        (song.elsewhere, "another playlist has it", "not every playlist can be read"),
        (song.in_player, "it is in the player", "the player does not answer"),
        (LIKED in spare and song.liked, "you like it", "the liked songs cannot be read"),
        (PLAYED in spare and song.played, "you listened to it", no_plays),
    )


def is_undecided(song: Song, saved: bool | None, spare: Collection[str]) -> bool:
    """Whether `song` stays only because something cannot be known, so that it is worth asking again."""
    holds = [reason[0] for reason in _reasons(song, saved, spare)]
    return True not in holds and None in holds


def is_spared(song: Song, spare: Collection[str]) -> bool:
    """Whether a `song` that stays must be remembered, since no other playlist speaks for it."""
    reasons = (
        song.elsewhere is None,
        song.in_player,
        LIKED in spare and song.liked,
        PLAYED in spare and song.played,
    )
    return any(reason is not False for reason in reasons)


def _not(value: bool | None) -> bool | None:
    return None if value is None else not value
