"""The table of cases: which songs of a day of recommendations may go. Whatever nobody can tell keeps a song."""

from __future__ import annotations

from dataclasses import replace
from itertools import product

import pytest

from musicctl.services.daily_cleanup import (
    AFTER,
    DELETE,
    KEEP,
    LIKED,
    PLAYED,
    SPARE,
    Song,
    is_spared,
    is_undecided,
    why_it_stays,
)

UNWANTED = Song("Juno Reed - Tide.mp3", True, False, False, False, False)
NEW_BUT = [
    ("nothing speaks for it", {}, False, SPARE, ""),
    ("there before that day", {"downloaded": False}, False, SPARE, "there before"),
    ("an old daily.json, without files", {"downloaded": None}, False, SPARE, "where it came from"),
    ("in another playlist", {"elsewhere": True}, False, SPARE, "another playlist"),
    ("a playlist that cannot be read", {"elsewhere": None}, False, SPARE, "can be read"),
    ("it plays or waits", {"in_player": True}, False, SPARE, "in the player"),
    ("a player that does not answer", {"in_player": None}, False, SPARE, "does not answer"),
    ("the day is saved", {}, True, SPARE, "saved"),
    ("unreadable whether it is saved", {}, None, SPARE, "not known"),
    ("liked", {"liked": True}, False, SPARE, "like it"),
    ("liked, only that spares", {"liked": True}, False, (LIKED,), "like it"),
    ("liked, only played spares", {"liked": True}, False, (PLAYED,), ""),
    ("liked, nothing spares", {"liked": True}, False, (), ""),
    ("unreadable liked songs", {"liked": None}, False, (LIKED,), "cannot be read"),
    ("unreadable liked songs that spare nothing", {"liked": None}, False, (PLAYED,), ""),
    ("played", {"played": True}, False, SPARE, "listened to it"),
    ("played, only that spares", {"played": True}, False, (PLAYED,), "listened to it"),
    ("played, only liked spares", {"played": True}, False, (LIKED,), ""),
    ("played, nothing spares", {"played": True}, False, (), ""),
    ("no plays can be read", {"played": None}, False, (PLAYED,), "cannot be read"),
    ("nobody counted", {"played": None, "counted": False}, False, SPARE, "nobody counted"),
    ("nobody counted, and plays spare nothing", {"played": None, "counted": False}, False, (LIKED,), ""),
    ("no plays can be read, and they spare nothing", {"played": None}, False, (LIKED,), ""),
]


@pytest.mark.parametrize(
    ("facts", "saved", "spare", "why"), [case[1:] for case in NEW_BUT], ids=[c[0] for c in NEW_BUT]
)
def test_may_it_go(
    facts: dict[str, bool | None], saved: bool | None, spare: tuple[str, ...], why: str
) -> None:
    song = replace(UNWANTED, **facts)  # type: ignore[arg-type]
    told = why_it_stays(song, DELETE, saved, spare)
    assert (why in told and bool(told)) if why else told == ""
    assert why_it_stays(song, KEEP, saved, spare) == "nothing is deleted"


def test_only_one_state_of_all_lets_a_song_go() -> None:
    states = (True, False, None)
    for facts in product(states, repeat=6):
        *known, saved = facts
        if why_it_stays(Song("a.mp3", *known), DELETE, saved, SPARE) == "":
            assert facts == (True, False, False, False, False, False)


@pytest.mark.parametrize("after", ["", "Delete", "remove", "keep"])
def test_a_value_that_means_nothing_deletes_nothing(after: str) -> None:
    assert why_it_stays(UNWANTED, after, False, ()) != ""


def test_nothing_is_deleted_by_default() -> None:
    assert AFTER[0] == KEEP


@pytest.mark.parametrize(
    ("facts", "spare", "noted"),
    [
        ({"downloaded": False}, SPARE, False),
        ({"elsewhere": True}, SPARE, False),
        ({"elsewhere": None}, SPARE, True),
        ({"in_player": True}, (), True),
        ({"in_player": None}, (), True),
        ({"elsewhere": True, "liked": True}, SPARE, True),
        ({"elsewhere": True, "liked": True}, (PLAYED,), False),
        ({"played": True}, (PLAYED,), True),
        ({"played": None}, (PLAYED,), True),
        ({"played": True}, (LIKED,), False),
    ],
)
def test_which_songs_are_remembered(
    facts: dict[str, bool | None], spare: tuple[str, ...], noted: bool
) -> None:
    assert is_spared(replace(UNWANTED, **facts), spare) is noted  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("facts", "saved", "again"),
    [
        ({}, False, False),
        ({"played": None}, False, True),
        ({"in_player": None}, False, True),
        ({"in_player": None, "played": True}, False, False),
        ({"in_player": None}, True, False),
        ({"downloaded": False, "in_player": None}, False, False),
        ({"elsewhere": True, "played": None}, False, False),
    ],
)
def test_which_songs_are_asked_about_again(facts: dict[str, bool | None], saved: bool, again: bool) -> None:
    assert is_undecided(replace(UNWANTED, **facts), saved, SPARE) is again  # type: ignore[arg-type]
