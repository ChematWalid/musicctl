"""The artists of the year."""

from __future__ import annotations

from typing import Any

from ...ui.plural import count
from .base import (
    TOP,
    Chapter,
    Review,
    Tally,
    artist_row,
    estimate_note,
    files_of,
    notes,
    ranked,
    since_note,
    tally,
)


def _row(review: Review, key: str, it: Tally) -> dict[str, Any]:
    [(month, _), *_] = ranked(tally(it.listens, lambda x: (x.at.month,)))
    earlier = (x for x in review.before if key in x.song.artists)
    first = next(earlier, it.listens[0])
    return artist_row(review, key, it) | {"first_played": first.at.isoformat(), "month": month}


def chapter(review: Review) -> Chapter | None:
    """The most played artists, since when, and the month that was theirs."""
    artists = review.artists
    if not artists:
        return None
    rows = [_row(review, key, it) for key, it in artists[:TOP]]
    return Chapter(
        "Your top artists",
        f"{rows[0]['name']} was your artist of {review.year}, with {count(rows[0]['plays'], 'play')}.",
        {"different": len(artists), "top": rows},
        files_of(rows),
        notes(since_note(review), estimate_note([x for _, it in artists[:TOP] for x in it.listens])),
    )
