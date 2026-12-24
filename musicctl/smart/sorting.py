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

from ..core.naming import sort_text

if TYPE_CHECKING:
    from .context import Candidate


def sort_texts(c: Candidate) -> dict[str, Any]:
    """What `c` is compared by where its shown values are not enough."""
    texts = {"title": c.title, "artist": c.artist, "album": c.tags.album}
    return {
        **{key: sort_text(text) for key, text in texts.items()},
        "disc": c.tags.disc,
        "track": c.tags.track,
    }


def added(c: Candidate) -> float:
    """
    When `c` came into the library, in seconds since 1970; 0 when that is not known.

    Rounded, so that it is the same number after its way through JSON.
    """
    return round(c.added, 3)


def _album(c: Candidate) -> tuple[str, int, int]:
    return sort_text(c.tags.album), c.tags.disc, c.tags.track


def _artist(c: Candidate) -> tuple[str, str, str]:
    return sort_text(c.artist), sort_text(c.tags.album), sort_text(c.title)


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
"""What to compare, and whether a song has no such value: those come last in both directions."""
DESCENDING_BY_DEFAULT = {"plays", "last_played", "added", "tracks"}
"""`tracks` is of artists and albums."""
NEEDS_PLAYS = {"plays", "last_played"}


def sort_known[T](
    items: list[T], value: Callable[[T], Any], is_empty: Callable[[T], bool], key: str, reverse: bool
) -> list[T]:
    """`items` by `value`, in the direction that is usual for `key` or the other; empty ones come last."""
    known = [it for it in items if not is_empty(it)]
    known.sort(key=value, reverse=(key in DESCENDING_BY_DEFAULT) != reverse)
    return known + [it for it in items if is_empty(it)]


def sort_tracks(tracks: list[Candidate], key: str, reverse: bool = False) -> None:
    """
    Sort in place by a `SORTERS` key, `random`, or (no key) only reverse when asked.

    Songs that compare equal keep their order, also in reverse.
    """
    if key == "random":
        random.shuffle(tracks)
    elif key in SORTERS:
        value, is_empty = SORTERS[key]
        tracks[:] = sort_known(tracks, value, is_empty, key, reverse)
    elif reverse:
        tracks.reverse()
