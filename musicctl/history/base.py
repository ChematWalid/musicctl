"""Play model, provider interface and registry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from ..core.config import MusicConfig
from ..registry import Registry


@dataclass(frozen=True)
class Play:
    """One listen.

    Attributes:
        played_at: When playback happened (timezone-aware, UTC).
        artist: Artists, comma-separated.
        title: Track title.
        path: Local file path when the player knows it.
        duration: Track length in seconds (0 if unknown).
        player: Name of the player that recorded it.
        logged_at: When it was recorded, if the provider tells (later than `played_at`).
        heard: Seconds of listening (None: unknown).
        estimated: `heard` was not measured, but follows from the length and the next play.
        source: What it was started from, as `str(Source)` writes it, such as `playlist:Gym` ("" if unknown).
        album: Its album when the provider tells.
    """

    played_at: datetime
    artist: str
    title: str
    path: str = ""
    duration: int = 0
    player: str = ""
    logged_at: datetime | None = None
    heard: int | None = None
    estimated: bool = False
    source: str = ""
    album: str = ""

    @property
    def cursor(self) -> datetime:
        """Position in the provider's recording order (plays of two players can overlap)."""
        return self.logged_at or self.played_at

    @property
    def label(self) -> str:
        """`Artist - Title` (or the title alone)."""
        return f"{self.artist} - {self.title}" if self.artist else self.title

    @classmethod
    def from_label(
        cls, label: str, played_at: datetime, path: str = "", duration: int = 0, player: str = ""
    ) -> Play:
        """Split an `Artist - Title` label."""
        artist, sep, title = label.partition(" - ")
        if not sep:
            return cls(played_at, "", label.strip(), path, duration, player)
        return cls(played_at, artist.strip(), title.strip(), path, duration, player)


@runtime_checkable
class HistoryProvider(Protocol):
    """Reads plays from a player or service.

    Attributes:
        name: Registry name (`--source` value).
        local: True when the provider records plays itself (scrobble source), False for services.
    """

    name: str
    local: bool

    def configured(self, cfg: MusicConfig) -> bool:
        """Whether this provider can be used with the current config/secrets."""
        ...

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Plays after `since` (all available when None), oldest first."""
        ...


@runtime_checkable
class OwnScrobbles(Protocol):
    """A provider of which not every play may be sent to a service."""

    def to_scrobble(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """The plays after `since` that may be sent. Raises `UsageError` if none ever may."""
        ...


DEFAULT = "all"
"""The provider that is used when `[history] source` is not set."""

HISTORY: Registry[HistoryProvider] = Registry("history provider", "musicctl.history")
