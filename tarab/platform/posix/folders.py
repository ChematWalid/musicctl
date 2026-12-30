"""Where Tarab keeps its files unless the configuration says otherwise. `~` is the home of the user."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .. import former

CONFIG = former.folder("~/.config")
OLD_CONFIG = "~/.config/spotify-sync"
STATE = former.folder("~/.local/state")
LIBRARY = former.library("~/Music", CONFIG, STATE)
TRACKS = f"{LIBRARY}/Tracks"
PLAYLISTS = f"{LIBRARY}/Playlists"


def music() -> Path:
    """Where this user keeps music, by the settings of the desktop. There the home itself means no such folder."""
    file = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "user-dirs.dirs"
    text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
    found = re.search(r'^XDG_MUSIC_DIR="((?:\\.|[^"\\])*)"', text, re.M)
    named = re.sub(r"\\(.)", r"\1", found[1]) if found else ""
    folder = Path.home() / re.sub(r"^\$HOME(/|$)", "", named)
    return folder if folder != Path.home() else folder / "Music"
