"""Where musicctl keeps its files unless the configuration says otherwise."""

import sys

if sys.platform == "win32":
    from .windows.folders import CONFIG, OLD_CONFIG, PLAYLISTS, STATE, TRACKS
else:
    from .posix.folders import CONFIG, OLD_CONFIG, PLAYLISTS, STATE, TRACKS

__all__ = ["CONFIG", "OLD_CONFIG", "PLAYLISTS", "STATE", "TRACKS"]
