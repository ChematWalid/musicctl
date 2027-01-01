"""Names and places in a backup."""

from __future__ import annotations

import os
import re

from ..core.naming import AUDIO_EXTENSIONS
from ..history.journal import FILENAMES as PLAYS
from ..ops.library.identity import FILENAME as FOLDERS
from ..ops.library.plan import PLAN as MOVE
from ..platform.names import allowed
from ..services.last_played import FILENAME as LAST_PLAYED
from ..services.suggestions import LAST as LAST_SUGGESTIONS
from ..smart.tags import CACHE_FILENAME as TAGS_CACHE

FORMAT = 1
MANIFEST = "backup.json"
CONFIG = "config.toml"
PINS = "local_additions.json"
INDEX = "tracks_index.json"
SCROBBLES = "scrobble_state.json"
TRACK_SUFFIXES = AUDIO_EXTENSIONS | {".lrc"}
THEMES = "themes"
PICTURES = "pictures"
"""Those that were chosen for playlists."""
MAX_TEXT_BYTES = 64 * 1024**2
_SECRET_FILE = re.compile(r"session|auth|token|secret|passw|cookie|credential|^serve\.json$", re.IGNORECASE)
"""`serve.json` holds the access token of a running `tarab serve`."""

_UNSEEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
"""
Commands to a terminal, ends of lines, and what turns the direction of all that follows.

What joins letters or emoji, and the marks of direction in Arabic and Hebrew names, is not here.
"""


def shown(text: str) -> str:
    """`text` as it can be printed, wherever it is from."""
    return _UNSEEN.sub("", text)


def name_problem(name: str) -> str:
    """Why `name` cannot be a file name in a backup ("" when it can): it must be one safe path part."""
    if name in ("", ".", "..") or re.search(r"[/\\\x00-\x1f]", name):
        return "not a plain file name"
    if not allowed(name):
        return "not a valid file name on this computer"
    try:
        name.encode()
    except UnicodeEncodeError:
        return "not valid Unicode"
    return ""


def is_state(name: str) -> bool:
    """Whether a state file belongs in a backup (not a cache, a login, or full of paths of this machine)."""
    hidden = (
        name.startswith(".")
        or name in (TAGS_CACHE, LAST_PLAYED, LAST_SUGGESTIONS, FOLDERS, MOVE)
        or _SECRET_FILE.search(name) is not None
    )
    return (name.endswith(".json") and not hidden) or name in PLAYS


def private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)
