"""Player/app/service sinks. Importing this package registers every built-in sink."""

from . import audacious as audacious
from . import cliamp as cliamp
from . import cmus as cmus
from . import device as device
from . import folder as folder
from . import jellyfin as jellyfin
from . import mpd as mpd
from . import subsonic as subsonic
from . import termusic as termusic
from . import ytmusic as ytmusic
from .base import SINKS as SINKS
from .base import Sink as Sink
from .base import enabled_sinks as enabled_sinks
from .base import is_enabled as is_enabled
