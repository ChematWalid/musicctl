"""LRCLIB (https://lrclib.net): free synced lyrics, no account."""

from __future__ import annotations

from typing import Any

from ...errors import MusicctlError
from ...sinks.http import build_url, request_json
from ..lrc import LyricLine, parse
from .base import LYRIC_SOURCES, FetchedLyrics, TrackQuery

API = "https://lrclib.net/api"
USER_AGENT = "musicctl/0.1 (https://github.com/ChematWalid/musicctl)"
DURATION_TOLERANCE = 3


def _synced(item: dict[str, Any] | None) -> list[LyricLine]:
    return parse(str(item.get("syncedLyrics") or "")) if item else []


def fetch(artist: str, title: str, duration: int) -> list[LyricLine]:
    """Timed lyrics for a track: exact match first, then a search filtered by duration."""
    headers = {"User-Agent": USER_AGENT}
    params = [("artist_name", artist), ("track_name", title)] + (
        [("duration", str(duration))] if duration else []
    )
    try:
        lines = _synced(request_json("GET", build_url(API, "/get", params), headers))
    except MusicctlError as exc:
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
        close = not duration or abs(int(item.get("duration") or 0) - duration) <= DURATION_TOLERANCE
        if close and item.get("syncedLyrics"):
            return _synced(item)
    return []


class LRCLib:
    """Line-timed lyrics (free, no account)."""

    name = "lrclib"
    provides_words = False

    def fetch(self, query: TrackQuery) -> FetchedLyrics:
        """Timed lines for the track."""
        return FetchedLyrics(lines=fetch(query.artist, query.title, query.duration))


LYRIC_SOURCES.register("lrclib", LRCLib())
