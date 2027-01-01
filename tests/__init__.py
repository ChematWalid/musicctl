"""
Python reads this before Tarab, which looks at its import for folders that the user has under its former name.

So the real home is out of reach from here on, not only while a test runs: an import there would choose for all tests.
"""

import os
import sys
import tempfile
from pathlib import Path

HOME = "USERPROFILE" if sys.platform == "win32" else "HOME"
REAL_HOME = Path.home()
EMPTY_HOME = tempfile.TemporaryDirectory(prefix="tarab-home-")


def of_home(home: Path) -> dict[str, str]:
    """What the environment says of a home on either system."""
    return {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData/Roaming"),
        "LOCALAPPDATA": str(home / "AppData/Local"),
    }


os.environ.update(of_home(Path(EMPTY_HOME.name)))
