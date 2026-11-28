"""Remote playlist sources (Spotify, ...). Importing this package registers built-in sources."""

from . import spotify as spotify
from . import ytmusic as ytmusic
from .base import SOURCES as SOURCES
from .base import RemoteTrack as RemoteTrack
from .base import Source as Source
