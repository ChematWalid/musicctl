"""Last.fm artist top tags as genres (needs secret `lastfm.api_key`)."""

from __future__ import annotations

from ..core.config import MusicConfig
from ..core.secrets import get_secret
from ..history.lastfm import call
from .base import GENRE_PROVIDERS
from .musicbrainz import official_genres

MIN_WEIGHT = 10


class LastFMGenres:
    """`artist.getTopTags`, keeping tags that are real genre names and weighted >= 10%."""

    name = "lastfm"
    min_interval = 0.25

    def configured(self, cfg: MusicConfig) -> bool:
        """True when a Last.fm API key is available."""
        return get_secret("lastfm.api_key") is not None

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        """Genre-like top tags, most used first."""
        data = call({"method": "artist.getTopTags", "artist": artist, "autocorrect": "1"})
        genres = official_genres()
        tags = data.get("toptags", {}).get("tag", [])
        return [
            t["name"]
            for t in tags
            if int(t.get("count", 0)) >= MIN_WEIGHT and t.get("name", "").lower() in genres
        ]


GENRE_PROVIDERS.register("lastfm", LastFMGenres())
