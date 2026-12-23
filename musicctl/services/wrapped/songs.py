"""The songs of the year."""

from __future__ import annotations

from ...ui.plural import count
from .base import Chapter, Review, files_of, since_note, song_row

PLAYLIST_SONGS = 100


def chapter(review: Review) -> Chapter | None:
    """The most played songs: enough for a playlist."""
    songs = review.songs
    if not songs:
        return None
    rows = [song_row(song, it) for song, it in songs[:PLAYLIST_SONGS]]
    best, it = songs[0]
    return Chapter(
        "Your top songs",
        f"Your song of {review.year} is {best}, with {count(it.plays, 'play')}.",
        {"different": len(songs), "top": rows},
        files_of(rows[:5]),
        since_note(review),
    )
