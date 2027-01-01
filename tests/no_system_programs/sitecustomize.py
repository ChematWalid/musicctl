"""
Python reads this when it starts: a Tarab that a test starts has no network, and on Windows finds no program of the
system either.

The registry and the folders for all users do not follow the environment. On Linux Tarab adds only a folder of
the home, which tests replace.
"""

from __future__ import annotations

import os
import sys
from contextlib import suppress
from pathlib import Path

OF_THE_USER = ("%LOCALAPPDATA%/Microsoft/WinGet/Links", "%USERPROFILE%/.local/bin")

if str(Path(__file__).parent) in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    import network

    sys.addaudithook(network.refuse)
    if sys.platform == "win32":
        with suppress(ImportError):
            from tarab.platform.windows import programs

            programs.FOLDERS = OF_THE_USER  # type: ignore[assignment]
            programs._registered = lambda key, name="": ""
