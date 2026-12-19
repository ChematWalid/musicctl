"""Listening history providers and scrobbling. Importing registers built-in providers."""

from . import cliamp as cliamp
from . import lastfm as lastfm
from . import listenbrainz as listenbrainz
from . import mpris as mpris
from .base import HISTORY as HISTORY
from .base import HistoryProvider as HistoryProvider
from .base import Play as Play
