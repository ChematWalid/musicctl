"""LRCLIB (https://lrclib.net): free synced lyrics, no account."""

from __future__ import annotations

from typing import Any

from ...errors import TarabError
from ...sinks.http import build_url, request_json
from ..lrc import LyricLine, parse
from .base import LYRIC_SOURCES, FetchedLyrics, TrackQuery

API = "https://lrclib.net/api"
USER_AGENT = "tarab/0.1 (https://github.com/ChematWalid/musicctl)"
DURATION_TOLERANCE = 3


def _synced(item: dict[str, Any] | None) -> list[LyricLine]:
    return parse(str(item.get("syncedLyrics") or "")) if item else []


def _is_song(item: dict[str, Any], query: TrackQuery) -> bool:
    artist, seconds = str(item.get("artistName") or ""), float(item.get("duration") or 0)
    artists = (artist,) if artist else ()
    return query.is_song(str(item.get("trackName") or ""), artists, seconds, DURATION_TOLERANCE)


def fetch(query: TrackQuery) -> list[LyricLine]:
    """Timed lyrics for a track: exact match first, then the first hit of a search that is the same song."""
    artist, title, duration = query.artist, query.title, query.duration
    headers = {"User-Agent": USER_AGENT}
    params = [("artist_name", artist), ("track_name", title)] + (
        [("duration", str(duration))] if duration else []
    )
    try:
        lines = _synced(request_json("GET", build_url(API, "/get", params), headers))
    except TarabError as exc:
        if "HTTP 404" not in str(exc):
            raise
        lines = []
    if lines:
        return lines
    results = (
        request_json(
            "GET", build_url(API, "/search", [("track_name", title), ("artist_name", artist)]), headers
        )
        or []
    )
    for item in results:
        if item.get("syncedLyrics") and _is_song(item, query):
            return _synced(item)
    return []


class LRCLib:
    """Line-timed lyrics (free, no account)."""

    name = "lrclib"
    provides_words = False

    def fetch(self, query: TrackQuery) -> FetchedLyrics:
        """Timed lines for the track."""
        return FetchedLyrics(lines=fetch(query))


LYRIC_SOURCES.register("lrclib", LRCLib())
