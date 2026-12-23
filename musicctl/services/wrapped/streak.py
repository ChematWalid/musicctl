"""Days in a row."""

from __future__ import annotations

from ..stats import runs_of_days
from .base import Chapter, Review, cover_of, day_text


def chapter(review: Review) -> Chapter | None:
    """The longest run of days with music in the year."""
    runs = runs_of_days({x.day for x in review.listens})
    first, last = max(runs, key=lambda run: run[1] - run[0], default=(None, None))
    if first is None or last is None or first == last:
        return None
    days = (last - first).days + 1
    cover = cover_of(x for x in review.listens if first <= x.day <= last)
    return Chapter(
        "Your longest streak",
        f"{days} days in a row with music, from {day_text(first)} to {day_text(last)}.",
        {"days": days, "from": first.isoformat(), "to": last.isoformat()},
        [cover] if cover else [],
    )
