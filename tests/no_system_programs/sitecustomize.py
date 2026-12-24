"""
Python reads this when it starts: a musicctl that a test starts on Windows finds no program of the system either.

The registry and the folders for all users do not follow the environment. On Linux musicctl adds only a folder of
the home, which tests replace.
"""

from __future__ import annotations

import os
from contextlib import suppress
from pathlib import Path

OF_THE_USER = ("%LOCALAPPDATA%/Microsoft/WinGet/Links", "%USERPROFILE%/.local/bin")

if str(Path(__file__).parent) in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    with suppress(ImportError):
        from musicctl.platform.windows import programs

        programs.FOLDERS = OF_THE_USER  # type: ignore[assignment]
        programs._registered = lambda key, name="": ""
