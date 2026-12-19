"""Genre provider interface and registry."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..core.config import MusicConfig
from ..registry import Registry


@runtime_checkable
class GenreProvider(Protocol):
    """Looks up genres for an artist.

    Attributes:
        name: Registry name (`--source` value).
        min_interval: Seconds to wait between requests (rate limit).
    """

    name: str
    min_interval: float

    def configured(self, cfg: MusicConfig) -> bool:
        """Whether the provider can be used (keys present...)."""
        ...

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        """Genres for `artist`, most relevant first (empty when unknown)."""
        ...


GENRE_PROVIDERS: Registry[GenreProvider] = Registry("genre provider", "musicctl.genre_providers")
