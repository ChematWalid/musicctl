"""Player/app/service sinks. Importing this package registers every built-in sink."""

from . import cliamp as cliamp
from . import mpd as mpd
from .base import SINKS as SINKS
from .base import Sink as Sink
from .base import enabled_sinks as enabled_sinks
