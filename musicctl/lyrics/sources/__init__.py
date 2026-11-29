"""Lyric sources. Importing this package registers every built-in source."""

from . import lrclib as lrclib
from . import netease as netease
from .base import LYRIC_SOURCES as LYRIC_SOURCES
from .base import FetchedLyrics as FetchedLyrics
from .base import LyricSource as LyricSource
from .base import TrackQuery as TrackQuery
