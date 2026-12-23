"""How the year began."""

from __future__ import annotations

from .base import Chapter, Review, day_text, since_note


def chapter(review: Review) -> Chapter | None:
    """The first song of the year."""
    if not review.listens:
        return None
    first = review.listens[0]
    song, known = first.song, "known " if review.since else ""
    return Chapter(
        "The first song",
        f"Your first {known}song of {review.year} was {song}, on {day_text(first.day)}.",
        {"artist": song.artist, "title": song.title, "file": song.file, "played_at": first.at.isoformat()},
        [song.file] if song.file else [],
        since_note(review),
    )
