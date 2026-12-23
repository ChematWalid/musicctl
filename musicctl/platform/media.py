"""Players of any origin: which ones run, what they play, and what they are told. Named as in MPRIS."""

import sys

if sys.platform == "win32":
    from .windows.media import (
        BUS_ERRORS,
        BUS_PREFIX,
        INTERFACE,
        OBJECT,
        OWN_NAME,
        BusPlayer,
        bus_players,
        monitor,
        session_bus,
    )
else:
    from .posix.media import (
        BUS_ERRORS,
        BUS_PREFIX,
        INTERFACE,
        OBJECT,
        OWN_NAME,
        BusPlayer,
        bus_players,
        monitor,
        session_bus,
    )

__all__ = [
    "BUS_ERRORS",
    "BUS_PREFIX",
    "INTERFACE",
    "OBJECT",
    "OWN_NAME",
    "BusPlayer",
    "bus_players",
    "monitor",
    "session_bus",
]
