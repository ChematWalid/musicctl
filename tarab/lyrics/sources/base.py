"""Lyric source interface: line-timed and/or word-timed lyrics for a track."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from ...core.same_song import SECONDS, Recording, difference
from ...registry import Registry
from ..lrc import LyricLine
from ..words import WordLine


@dataclass(frozen=True)
class TrackQuery:
    """What we know about the track."""

    artist: str
    title: str
    duration: int = 0

    def is_song(self, title: str, artists: tuple[str, ...], seconds: float, leeway: float = SECONDS) -> bool:
        """Whether a search hit is this track: a service also gives what only resembles the words."""
        if self.artist and not artists:
            return False
        wanted = Recording(self.title, (self.artist,) if self.artist else (), self.duration)
        return not difference(wanted, Recording(title, artists, seconds), leeway)


@dataclass(frozen=True)
class FetchedLyrics:
    """A source's answer (either list may be empty); `source` is its name in the registry, set by who asks it."""

    lines: list[LyricLine] = field(default_factory=list)
    words: list[WordLine] = field(default_factory=list)
    source: str = ""


@runtime_checkable
class LyricSource(Protocol):
    """Fetches lyrics from one service.

    Attributes:
        name: Registry name.
        provides_words: Whether it can return word-level timing.
    """

    name: str
    provides_words: bool

    def fetch(self, query: TrackQuery) -> FetchedLyrics:
        """Lyrics for `query` (empty result when not found)."""
        ...


LYRIC_SOURCES: Registry[LyricSource] = Registry("lyric source", "tarab.lyric_sources")
