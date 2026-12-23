"""Artists who stay, and those who came back."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

from ...ui.plural import count
from .base import GAP_DAYS, TOP, Chapter, Review, Tally, artist_row, files_of, tally

SILENT_DAYS = 180


def _unrecorded(days: Sequence[date]) -> list[tuple[date, date]]:
    """The times without any play at all: nobody knows what was heard then."""
    return [(a, b) for a, b in pairwise(days) if b - a > timedelta(GAP_DAYS)]


def _silence(start: date, end: date, gaps: Sequence[tuple[date, date]]) -> int:
    """Days between two plays of an artist, without those that were not recorded."""
    unknown = sum((min(b, end) - max(a, start)).days for a, b in gaps if a < end and b > start)
    return (end - start).days - unknown


def _comebacks(review: Review, artists: Sequence[tuple[str, Tally]]) -> list[dict[str, Any]]:
    """Artists who were played again after a long time, the longest first."""
    gaps = _unrecorded(sorted({x.day for x in (*review.before, *review.listens)}))
    earlier = tally(review.before, lambda x: x.song.artists)
    found = []
    for key, it in artists:
        if key not in earlier:
            continue
        days = [earlier[key].listens[-1].day, *(x.day for x in it.listens)]
        silent, back = max((_silence(a, b, gaps), b) for a, b in pairwise(days))
        if silent >= SILENT_DAYS:
            found.append(artist_row(review, key, it) | {"silent_days": silent, "back_on": back.isoformat()})
    return sorted(found, key=lambda row: -int(row["silent_days"]))


def chapter(review: Review) -> Chapter | None:
    """Artists played in every year there is, and comebacks; needs an earlier year."""
    if not (review.before and review.listens):
        return None
    years = sorted({x.at.year for x in review.before})
    each: dict[int, set[str]] = {year: set() for year in years}
    for listen in review.before:
        each[listen.at.year].update(listen.song.artists)
    artists = review.artists
    always = [(key, it) for key, it in artists if all(key in each[year] for year in years)]
    rows = [artist_row(review, key, it) for key, it in always[:TOP]]
    back = _comebacks(review, artists)[:TOP]
    if not (rows or back):
        return None
    if rows:
        headline = f"{rows[0]['name']} was with you in every year that is known."
    else:
        headline = f"{back[0]['name']} came back after {count(back[0]['silent_days'], 'day')}."
    data = {"years": [*years, review.year], "always": rows, "comebacks": back}
    return Chapter("Old friends", headline, data, files_of([*rows, *back]))
