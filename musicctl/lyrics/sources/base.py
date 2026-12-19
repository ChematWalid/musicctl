"""Lyric source interface: line-timed and/or word-timed lyrics for a track."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from ...registry import Registry
from ..lrc import LyricLine
from ..words import WordLine


@dataclass(frozen=True)
class TrackQuery:
    """What we know about the track."""

    artist: str
    title: str
    duration: int = 0


@dataclass(frozen=True)
class FetchedLyrics:
    """A source's answer (either list may be empty)."""

    lines: list[LyricLine] = field(default_factory=list)
    words: list[WordLine] = field(default_factory=list)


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


LYRIC_SOURCES: Registry[LyricSource] = Registry("lyric source", "musicctl.lyric_sources")
