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
    """

    file: str
    downloaded: bool | None
    elsewhere: bool | None
    liked: bool | None
    played: bool | None
    in_player: bool | None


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
    reasons = (
        (saved, "the day is saved", "it is not known whether the day is saved"),
        (_not(song.downloaded), "it was there before", "it is not known where it came from"),
        (song.elsewhere, "another playlist has it", "not every playlist can be read"),
        (song.in_player, "it is in the player", "the player does not answer"),
        (LIKED in spare and song.liked, "you like it", "the liked songs cannot be read"),
        (PLAYED in spare and song.played, "you listened to it", "the plays cannot be read"),
    )
    return next(
        (unknown if holds is None else why for holds, why, unknown in reasons if holds is not False), ""
    )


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
