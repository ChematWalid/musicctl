"""MusicBrainz genres (no account needed): artist search tags filtered by the official genre list."""

from __future__ import annotations

import logging
import urllib.request
from functools import cache

from ..core.config import MusicConfig
from ..core.naming import normalize_key
from ..errors import MusicctlError
from ..sinks.http import build_url, request_json
from .base import GENRE_PROVIDERS

log = logging.getLogger("musicctl")

API = "https://musicbrainz.org/ws/2"
USER_AGENT = "musicctl/0.1 (https://github.com/ChematWalid/musicctl)"
MIN_SCORE = 90


@cache
def official_genres(api: str = API) -> frozenset[str]:
    """MusicBrainz's list of genre names (tags outside it, like "british", are ignored)."""
    req = urllib.request.Request(f"{api}/genre/all?fmt=txt", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8")
    except OSError as exc:
        raise MusicctlError(f"Cannot download the MusicBrainz genre list: {exc}") from exc
    return frozenset(line.strip().lower() for line in text.splitlines() if line.strip())


class MusicBrainzGenres:
    """1 request per artist; MusicBrainz asks clients to stay at or below 1 request/second."""

    name = "musicbrainz"
    min_interval = 1.1

    def configured(self, cfg: MusicConfig) -> bool:
        """Always usable."""
        return True

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        """Genres of the best-matching artist, by vote count."""
        api = str(cfg.section("tagging").get("musicbrainz_api", API))
        query = f'artist:"{artist}"'
        url = build_url(api, "/artist/", [("query", query), ("fmt", "json"), ("limit", "3")])
        data = request_json("GET", url, {"User-Agent": USER_AGENT})
        for candidate in (data or {}).get("artists", []):
            if int(candidate.get("score", 0)) < MIN_SCORE or normalize_key(
                candidate.get("name", "")
            ) != normalize_key(artist):
                continue
            genres = official_genres(api)
            tags = sorted(candidate.get("tags", []), key=lambda t: -int(t.get("count", 0)))
            return [t["name"] for t in tags if t.get("name", "").lower() in genres]
        return []


GENRE_PROVIDERS.register("musicbrainz", MusicBrainzGenres())
