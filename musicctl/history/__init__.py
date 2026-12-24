"""Listening history providers and scrobbling. Importing registers built-in providers."""

from . import cliamp as cliamp
from . import everything as everything
from . import imported as imported
from . import lastfm as lastfm
from . import listenbrainz as listenbrainz
from . import mpris as mpris
from . import phone as phone
from .base import DEFAULT as DEFAULT
from .base import HISTORY as HISTORY
from .base import HistoryProvider as HistoryProvider
from .base import Play as Play
