"""What was new."""

from __future__ import annotations

from ...ui.plural import count
from .base import TOP, Chapter, Review, artist_row, day_text, files_of, song_row


def chapter(review: Review) -> Chapter | None:
    """Artists and songs heard for the first time; needs an earlier year to compare with."""
    if not (review.before and review.listens):
        return None
    known_songs = {x.song.key for x in review.before}
    known_artists = {key for x in review.before for key in x.song.artists}
    songs, artists = review.songs, review.artists
    new_songs = [(song, it) for song, it in songs if song.key not in known_songs]
    new_artists = [(key, it) for key, it in artists if key not in known_artists]
    if not new_songs:
        return None
    song_rows = [song_row(song, it) for song, it in new_songs[:TOP]]
    artist_rows = [artist_row(review, key, it) for key, it in new_artists[:TOP]]
    start = review.before[0].day
    best = (
        f"{artist_rows[0]['name']} was the best discovery"
        if artist_rows
        else f"{new_songs[0][0]} the best one"
    )
    return Chapter(
        "Your discoveries",
        f"You heard {count(len(new_songs), 'song')} and {count(len(new_artists), 'artist')} for the first "
        f"time; {best}.",
        {
            "new_songs": len(new_songs),
            "new_artists": len(new_artists),
            "share_of_songs": len(new_songs) / len(songs),
            "share_of_artists": len(new_artists) / len(artists) if artists else 0.0,
            "songs": song_rows,
            "artists": artist_rows,
        },
        files_of([*artist_rows, *song_rows]),
        f"New means: not played since {day_text(start)} {start.year}, when the record begins.",
    )
