"""The year month by month."""

from __future__ import annotations

from .base import Chapter, Review, artist_row, files_of, ranked, song_row, tally, top_artists, top_songs


def chapter(review: Review) -> Chapter | None:
    """The favourite artist and song of each month with plays; needs two of them."""
    months = tally(review.listens, lambda x: (x.at.month,))
    if len(months) < 2:
        return None
    rows = []
    for month, it in months.items():
        artists = top_artists(it.listens)
        rows.append(
            {
                "month": month,
                "plays": it.plays,
                "seconds": it.seconds,
                "artist": artist_row(review, *artists[0]) if artists else None,
                "song": song_row(*top_songs(it.listens)[0]),
            }
        )
    [(_, most), *_] = ranked(months)
    songs = [row["song"] for row in rows if isinstance(row["song"], dict)]
    return Chapter(
        "Month by month",
        f"{most.listens[0].at:%B} was the month with the most music.",
        {"months": rows},
        files_of(songs),
    )
