"""The day with the most music."""

from __future__ import annotations

from ...ui.plural import count, long_time
from .base import TOP, Chapter, Review, day_text, estimate_note, files_of, song_row, tally, top_songs


def chapter(review: Review) -> Chapter | None:
    """The busiest day, and what was played on it; needs a second one."""
    days = tally(review.listens, lambda x: (x.day,))
    if len(days) < 2:
        return None
    day, it = max(days.items(), key=lambda item: (item[1].seconds, item[1].plays))
    rows = [song_row(song, on_day) for song, on_day in top_songs(it.listens)[:TOP]]
    plays = count(it.plays, "play")
    much = f"{long_time(it.seconds)} of music, {plays}" if it.seconds else plays
    return Chapter(
        "Your busiest day",
        f"On {day_text(day)}, a {day:%A}, it was {much}.",
        {"day": day.isoformat(), "plays": it.plays, "seconds": it.seconds, "top": rows},
        files_of(rows),
        estimate_note(it.listens),
    )
