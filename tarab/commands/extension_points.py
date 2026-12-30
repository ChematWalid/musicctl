"""Everything that a plugin can add to. It loads all of musicctl, so only plugins need it."""

from __future__ import annotations

from types import FunctionType
from typing import Any

from ..download.providers import URL_PROVIDERS, UrlProvider
from ..formats import FORMATS, PlaylistFormat
from ..health import CHECKS, Check
from ..history import HISTORY, HistoryProvider
from ..language.expr import FIELDS, Field
from ..lyrics.sources import LYRIC_SOURCES, LyricSource
from ..query.stages import STAGES, Stage
from ..registry import Registry
from ..remotes import REMOTES, Remote
from ..services.home import SECTIONS
from ..sinks import SINKS, Sink
from ..smart.starters import STARTERS, Starter
from ..sources import SOURCES
from ..sources.base import Source
from ..tagging import GENRE_PROVIDERS
from ..tagging.base import GenreProvider
from .base import COMMANDS, CommandSpec

REGISTRIES: tuple[tuple[Registry[Any], Any], ...] = (
    (COMMANDS, CommandSpec),
    (SINKS, Sink),
    (FORMATS, PlaylistFormat),
    (URL_PROVIDERS, UrlProvider),
    (HISTORY, HistoryProvider),
    (CHECKS, Check),
    (SOURCES, Source),
    (FIELDS, Field),
    (STAGES, Stage),
    (STARTERS, Starter),
    (SECTIONS, FunctionType),
    (LYRIC_SOURCES, LyricSource),
    (GENRE_PROVIDERS, GenreProvider),
    (REMOTES, Remote),
)
"""
Every extension point with the type its items must have. Importing them here also registers all built-ins
first, so whatever appears while a plugin runs is the plugin's.
"""
