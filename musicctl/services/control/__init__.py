"""
Controlling players and what they play now.

A player is reached over MPRIS, or over mpv's JSON IPC socket when musicctl started it in mpv. Both are
a `Control`; everything else is shared.
"""

from .actions import POLL_SECONDS, REACT_SECONDS, act, act_on, anything_plays, pause_others, settled
from .following import follow, jumped
from .mpv import MpvControl
from .players import find, idle, last, status
from .preview import preview
from .start import LOCK_FILENAME, play, play_in_background
from .state import ACTIONS, Control, LastTrackError, Status

__all__ = [
    "ACTIONS",
    "LOCK_FILENAME",
    "POLL_SECONDS",
    "REACT_SECONDS",
    "Control",
    "LastTrackError",
    "MpvControl",
    "Status",
    "act",
    "act_on",
    "anything_plays",
    "find",
    "follow",
    "idle",
    "jumped",
    "last",
    "pause_others",
    "play",
    "play_in_background",
    "preview",
    "settled",
    "status",
]
