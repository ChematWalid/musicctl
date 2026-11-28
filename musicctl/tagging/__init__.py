"""Writing metadata (genres...) into audio files. Importing registers genre providers."""

from . import lastfm as lastfm
from . import musicbrainz as musicbrainz
from .base import GENRE_PROVIDERS as GENRE_PROVIDERS
from .base import GenreProvider as GenreProvider
