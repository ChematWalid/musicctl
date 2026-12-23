"""How much was played."""

from __future__ import annotations

from typing import Any

from ...ui.plural import count, long_time
from .base import Chapter, Listen, Review, estimate_note, notes, since_note


def _sums(listens: list[Listen]) -> dict[str, Any]:
    return {
        "plays": len(listens),
        "seconds": sum(x.seconds or 0 for x in listens),
        "days": len({x.day for x in listens}),
    }


def chapter(review: Review) -> Chapter | None:
    """Time, plays and days with music, compared with the same part of the year before."""
    if not review.listens:
        return None
    sums, last = _sums(review.listens), review.last_year()
    before = {"year": review.year - 1, **_sums(last)} if last else None
    plays, days = count(sums["plays"], "play"), count(sums["days"], "day")
    listened = f"You listened for {long_time(sums['seconds'])}: {plays}" if sums["seconds"] else plays
    return Chapter(
        "Your time with music",
        f"{listened} on {days}.",
        {**sums, "before": before},
        review.cover,
        notes(since_note(review), estimate_note(review.listens)),
    )
