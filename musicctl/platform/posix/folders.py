"""Where musicctl keeps its files unless the configuration says otherwise. `~` is the home of the user."""

from __future__ import annotations

import os
import re
from pathlib import Path

CONFIG = "~/.config/musicctl"
OLD_CONFIG = "~/.config/spotify-sync"
STATE = "~/.local/state/musicctl"
TRACKS = "~/Music/musicctl/Tracks"
PLAYLISTS = "~/Music/musicctl/Playlists"


def music() -> Path:
    """Where this user keeps music, by the settings of the desktop."""
    file = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "user-dirs.dirs"
    text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
    found = re.search(r'^XDG_MUSIC_DIR="(?:\$HOME/)?([^"]+)"', text, re.M)
    return Path.home() / (found[1] if found else "Music")
