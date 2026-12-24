"""A home of nobody: musicctl also reads the players and histories of whoever runs it, whatever its config says."""

from __future__ import annotations

import os
from pathlib import Path

HOMES = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")
FOLDERS = ("CONFIG", "DATA", "STATE", "CACHE")
SESSION = ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
AS_STARTED = dict(os.environ)
"""For `adb`, which has to be found."""


def become_nobody(folder: Path) -> None:
    """From here on this process, and all that it starts, knows only `folder` as its home, and no player."""
    folder.mkdir(parents=True)
    os.environ.update(dict.fromkeys(HOMES, str(folder)))
    os.environ.update({f"XDG_{name}_HOME": str(folder / name.lower()) for name in FOLDERS})
    os.environ["PATH"] = str(folder / "no-programs")
    for name in SESSION:
        os.environ.pop(name, None)
