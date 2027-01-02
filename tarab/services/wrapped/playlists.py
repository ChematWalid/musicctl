"""The playlists of the year."""

from __future__ import annotations

from ...core.playlist_covers import PlaylistCovers
from ...errors import UsageError
from ...ui.plural import count
from ..place import Source
from .base import TOP, Chapter, Listen, Review, cover_of, files_of, ranked, tally


def _playlist(listen: Listen) -> list[str]:
    """One that a newer Tarab wrote is not understood."""
    if not listen.source:
        return []
    try:
        source = Source.parse(listen.source)
    except UsageError:
        return []
    return [source.name] if source.kind == "playlist" else []


def chapter(review: Review) -> Chapter | None:
    """The playlists from which most songs were played."""
    playlists = ranked(tally(review.listens, _playlist))
    if not playlists:
        return None
    store = review.ctx.store
    covers = PlaylistCovers(store.cfg.state_dir)
    rows = [
        {
            "name": name,
            "exists": store.exists(name),
            "file": cover_of(it.listens),
            "cover": covers.told(name),
            "plays": it.plays,
            "seconds": it.seconds,
        }
        for name, it in playlists[:TOP]
    ]
    known = sum(it.plays for _, it in playlists)
    return Chapter(
        "Your playlists",
        f"“{rows[0]['name']}” was your playlist of {review.year}.",
        {"different": len(playlists), "top": rows},
        files_of(rows),
        f"{known} of {count(len(review.listens), 'play')} are known to come from a playlist.",
    )
