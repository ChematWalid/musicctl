"""
URL download providers.

Each provider claims the URLs it can handle. Adding a source (SoundCloud, Bandcamp...)
means adding one module that registers a provider; the resolver picks it up.
"""

from __future__ import annotations

import re
from typing import Protocol, runtime_checkable

from ..core.config import MusicConfig
from ..core.models import TrackResult
from ..errors import UsageError
from ..registry import Registry
from .progress import ProgressCallback
from .spotdl import download_via_spotdl
from .ytdlp import download_via_ytdlp


@runtime_checkable
class UrlProvider(Protocol):
    """Downloads tracks from URLs it recognises."""

    name: str

    def matches(self, query: str) -> bool:
        """Whether `query` is a URL this provider handles."""
        ...

    def download(
        self,
        query: str,
        cfg: MusicConfig,
        artist: str,
        title: str,
        dry_run: bool,
        on_progress: ProgressCallback | None,
    ) -> TrackResult:
        """Download `query` into `Tracks/` and return the resulting file."""
        ...


OFFLINE = re.compile(
    r"name ?resolution|name or service not known|failed to resolve|resolve host|unreachable|getaddrinfo"
    r"|Connection refused|timed out",
    re.IGNORECASE,
)
"""In what yt-dlp and ytmusicapi print when they cannot reach YouTube."""
NO_NETWORK = "YouTube does not answer. Is there a network?"

_LISTS = re.compile(
    r"^https?://(?:(?:(?:www|music|m)\.)?youtube\.com/(?:playlist\b|channel/|c/|user/|@)"
    r"|open\.spotify\.com/(?:intl-\w+/)?(?:playlist|artist|user|show)/)",
    re.IGNORECASE,
)


def _refuse_lists(url: str, service: str) -> None:
    """All songs behind such a link would be downloaded, and all but one thrown away."""
    if _LISTS.match(url):
        raise UsageError(
            f"This link has many songs, and only one can be added at a time: {url}. "
            f"To get a whole playlist, add its link to those that are synced from {service}."
        )


URL_PROVIDERS: Registry[UrlProvider] = Registry("download provider", "musicctl.providers")


class YouTubeProvider:
    """youtube.com, youtu.be and music.youtube.com URLs via yt-dlp."""

    name = "youtube"
    pattern = re.compile(r"^https?://(www\.|music\.)?(youtube\.com|youtu\.be)/", re.IGNORECASE)

    def matches(self, query: str) -> bool:
        """Match YouTube / YouTube Music URLs."""
        return bool(self.pattern.match(query))

    def download(
        self,
        query: str,
        cfg: MusicConfig,
        artist: str,
        title: str,
        dry_run: bool,
        on_progress: ProgressCallback | None,
    ) -> TrackResult:
        """Download with yt-dlp, naming the file from `artist`/`title` when given."""
        _refuse_lists(query, "YouTube Music")
        return download_via_ytdlp(
            query, cfg, artist=artist, title=title, dry_run=dry_run, on_progress=on_progress
        )


VIDEO_ID = 11
"""Characters, at the end of what `video_url` returns."""
_VIDEO = re.compile(
    r"https?://(?:(?:www\.|music\.|m\.)?youtube\.com/watch\?(?:[^\s#]*&)?v=|youtu\.be/)([\w-]{11})(?:[&?#]\S*)?",
    re.IGNORECASE | re.ASCII,
)


def video_url(url: str) -> str:
    """The plain address of the one video that `url` leads to. Raises `UsageError` for anything else."""
    found = _VIDEO.fullmatch(url)
    if found is None:
        raise UsageError(f"Not the address of a YouTube video: {url!r}")
    return f"https://music.youtube.com/watch?v={found[1]}"


class SpotifyProvider:
    """open.spotify.com URLs via spotDL (keeps Spotify metadata, cover and lyrics)."""

    name = "spotify"
    pattern = re.compile(r"^https?://open\.spotify\.com/", re.IGNORECASE)

    def matches(self, query: str) -> bool:
        """Match Spotify web URLs."""
        return bool(self.pattern.match(query))

    def download(
        self,
        query: str,
        cfg: MusicConfig,
        artist: str,
        title: str,
        dry_run: bool,
        on_progress: ProgressCallback | None,
    ) -> TrackResult:
        """Download with spotDL."""
        _refuse_lists(query, "Spotify")
        return download_via_spotdl(query, cfg, dry_run=dry_run, on_progress=on_progress)


URL_PROVIDERS.register("youtube", YouTubeProvider())
URL_PROVIDERS.register("spotify", SpotifyProvider())


def provider_for(query: str) -> UrlProvider | None:
    """First registered provider that claims `query`, if any."""
    for _name, provider in URL_PROVIDERS.items():
        if provider.matches(query):
            return provider
    return None
