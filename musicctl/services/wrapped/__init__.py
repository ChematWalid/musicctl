"""
Your year in music: what was played in one year, in chapters.

To add a chapter, write a module with a function that takes a `Review` and returns a `Chapter`, or None when
there is too little for it, and name it in `CHAPTERS`.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import asdict
from typing import Any

from ...smart.context import EvalContext
from . import (
    albums,
    artists,
    clock,
    day,
    decades,
    discoveries,
    first,
    genres,
    loyal,
    months,
    playlists,
    repeat,
    songs,
    streak,
    time,
)
from .base import Chapter, Review, estimated_share, notes, since_note
from .reading import read

CHAPTERS: dict[str, Callable[[Review], Chapter | None]] = {
    "time": time.chapter,
    "first": first.chapter,
    "songs": songs.chapter,
    "artists": artists.chapter,
    "albums": albums.chapter,
    "genres": genres.chapter,
    "playlists": playlists.chapter,
    "discoveries": discoveries.chapter,
    "loyal": loyal.chapter,
    "day": day.chapter,
    "repeat": repeat.chapter,
    "clock": clock.chapter,
    "streak": streak.chapter,
    "months": months.chapter,
    "decades": decades.chapter,
}
"""In the order they are shown."""


def _nothing(review: Review, years: list[int]) -> str:
    others = f" There are some of {', '.join(map(str, years))}." if years else ""
    return f"There are no plays of {review.year}.{others} What you listen to can be counted from now on."


def wrapped(ctx: EvalContext, year: int | None = None, only: Collection[str] = ()) -> dict[str, Any]:
    """
    The review of `year` (None: this one) as JSON has it; docs/GUIDE.md describes it.

    Args:
        only: The chapters to make (default: all). Those with too little to tell are left out.
    """
    review, years = read(ctx, year)
    listens = review.listens
    found = {name: make(review) for name, make in CHAPTERS.items() if not only or name in only}
    return {
        "year": review.year,
        "years": years,
        "complete": review.year < review.now.year,
        "first": listens[0].at.isoformat() if listens else None,
        "last": listens[-1].at.isoformat() if listens else None,
        "estimated": round(estimated_share(listens), 3),
        "note": notes(since_note(review)) if listens else _nothing(review, years),
        "action": "" if listens else "count_plays",
        "chapters": [{"id": name, **asdict(it)} for name, it in found.items() if it],
    }
