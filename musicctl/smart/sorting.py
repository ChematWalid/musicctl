"""
The orders that songs can be sorted in.

The window sorts what it shows by itself (`gui/src/state/sorting.rs`), and a list plays in the order that
the `sort` stage gives: both must be the same. So the window compares `sort_texts`, and
`tests/golden/sorting.json` holds both to one result.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ..core.naming import fold

if TYPE_CHECKING:
    from .context import Candidate


def sort_text(text: str) -> str:
    """`text` as it is compared: without case, accents and a leading "The"."""
    folded = " ".join(fold(text).split())
    return folded.removeprefix("the ") or folded


def sort_texts(c: Candidate) -> dict[str, Any]:
    """What `c` is compared by where its shown values are not enough."""
    texts = {"title": c.title, "artist": c.artist, "album": c.tags.album}
    return {
        **{key: sort_text(text) for key, text in texts.items()},
        "disc": c.tags.disc,
        "track": c.tags.track,
    }


def added(c: Candidate) -> float:
    """When `c` came into the library, in seconds since 1970; 0 when that is not known."""
    return round(c.added, 3)  # so that it is the same number after its way through JSON


def _album(c: Candidate) -> tuple[str, int, int]:
    return sort_text(c.tags.album), c.tags.disc, c.tags.track


def _artist(c: Candidate) -> tuple[str, str, str]:
    return sort_text(c.artist), sort_text(c.tags.album), sort_text(c.title)


# What to compare, and whether a song has no such value: those come last in both directions.
SORTERS: dict[str, tuple[Callable[[Candidate], Any], Callable[[Candidate], bool]]] = {
    "plays": (lambda c: c.plays, lambda c: False),
    "last_played": (lambda c: c.last_played, lambda c: c.last_played is None),
    "added": (added, lambda c: not c.added),
    "artist": (_artist, lambda c: not sort_text(c.artist)),
    "title": (lambda c: sort_text(c.title), lambda c: not sort_text(c.title)),
    "album": (_album, lambda c: not sort_text(c.tags.album)),
    "genre": (lambda c: sort_text(c.tags.genre), lambda c: not sort_text(c.tags.genre)),
    "duration": (lambda c: c.duration, lambda c: not c.duration),
    "year": (lambda c: c.tags.year, lambda c: not c.tags.year),
}
DESCENDING_BY_DEFAULT = {"plays", "last_played", "added"}
NEEDS_PLAYS = {"plays", "last_played"}


def sort_tracks(tracks: list[Candidate], key: str, reverse: bool = False) -> None:
    """
    Sort in place by a `SORTERS` key, `random`, or (no key) only reverse when asked.

    Songs that compare equal keep their order, also in reverse.
    """
    if key == "random":
        random.shuffle(tracks)
    elif key in SORTERS:
        value, is_empty = SORTERS[key]
        empty = [t for t in tracks if is_empty(t)]
        known = [t for t in tracks if not is_empty(t)]
        known.sort(key=value, reverse=(key in DESCENDING_BY_DEFAULT) != reverse)
        tracks[:] = known + empty
    elif reverse:
        tracks.reverse()
