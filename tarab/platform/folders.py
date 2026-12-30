"""Where musicctl keeps its files unless the configuration says otherwise."""

import sys

if sys.platform == "win32":
    from .windows.folders import CONFIG, OLD_CONFIG, PLAYLISTS, STATE, TRACKS, music
else:
    from .posix.folders import CONFIG, OLD_CONFIG, PLAYLISTS, STATE, TRACKS, music

__all__ = ["CONFIG", "OLD_CONFIG", "PLAYLISTS", "STATE", "TRACKS", "music"]
