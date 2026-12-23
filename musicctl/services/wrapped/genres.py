"""The genres of the year."""

from __future__ import annotations

from ...ui.plural import count
from .base import TOP, Chapter, Review, cover_of, files_of, ranked, tally


def chapter(review: Review) -> Chapter | None:
    """The most played genres, from the tags of the library."""
    genres = ranked(tally(review.listens, lambda x: (x.song.genre,) if x.song.genre else ()))
    if not genres:
        return None
    known = sum(it.plays for _, it in genres)
    rows = [
        {"name": name, "file": cover_of(it.listens), "plays": it.plays, "seconds": it.seconds}
        for name, it in genres[:TOP]
    ]
    return Chapter(
        "Your genres",
        f"{rows[0]['name']} was the sound of your {review.year}.",
        {"different": len(genres), "top": rows},
        files_of(rows),
        f"The genre is known for {known} of {count(len(review.listens), 'play')}."
        if known < len(review.listens)
        else "",
    )
