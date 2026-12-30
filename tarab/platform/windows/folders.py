"""Where Tarab keeps its files unless the configuration says otherwise. `~` is the home of the user."""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

from .. import former

assert sys.platform == "win32"

MUSIC_ID = "{4BD8D571-6D19-48D3-BE97-422220080E43}"


def _short(folder: str) -> str:
    """With `~` and `/`, as it also stands in a config file."""
    path = Path(folder)
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return path.as_posix()


def music() -> Path:
    """The Music folder, which the user may have moved."""
    ident = ctypes.create_string_buffer(16)
    found = ctypes.c_wchar_p()
    ole = ctypes.WinDLL("ole32")
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ask = ctypes.WinDLL("shell32").SHGetKnownFolderPath
    ask.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    if ole.CLSIDFromString(ctypes.c_wchar_p(MUSIC_ID), ident) != 0 or ask(ident, 0, None, found) != 0:
        return Path.home() / "Music"
    folder = Path(found.value) if found.value else Path.home() / "Music"
    ole.CoTaskMemFree(found)
    return folder


CONFIG = former.folder(_short(os.environ.get("APPDATA") or str(Path.home() / "AppData/Roaming")))
OLD_CONFIG = CONFIG
"""`spotify-sync`, the script before Tarab, never ran here."""
STATE = former.folder(_short(os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")))
LIBRARY = former.library(_short(str(music())), CONFIG, STATE)
TRACKS = f"{LIBRARY}/Tracks"
PLAYLISTS = f"{LIBRARY}/Playlists"
