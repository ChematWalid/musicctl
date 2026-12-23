"""The albums of the year."""

from __future__ import annotations

from ...ui.plural import count
from ..collections import same
from .base import TOP, Chapter, Listen, Review, cover_of, files_of, ranked, tally


def _key(listen: Listen) -> list[tuple[str, str]]:
    song = listen.song
    return [(same(song.album), same(song.album_artist))] if song.album else []


def chapter(review: Review) -> Chapter | None:
    """The most played albums, as far as the songs tell theirs."""
    albums = ranked(tally(review.listens, _key))
    if not albums:
        return None
    rows = []
    for _, it in albums[:TOP]:
        named = next((x.song for x in it.listens if x.song.file), it.listens[0].song)
        rows.append(
            {
                "name": named.album,
                "artist": named.album_artist,
                "file": cover_of(it.listens),
                "plays": it.plays,
                "seconds": it.seconds,
            }
        )
    best, plays = rows[0], albums[0][1].plays
    unknown = sum(not x.song.album for x in review.listens)
    by = f" by {best['artist']}" if best["artist"] else ""
    return Chapter(
        "Your top albums",
        f"You kept coming back to “{best['name']}”{by}: {count(plays, 'play')}.",
        {"different": len(albums), "top": rows},
        files_of(rows),
        f"{count(unknown, 'play')} are of songs without a known album." if unknown else "",
    )
