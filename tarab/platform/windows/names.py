"""What a file may be called. This knows nothing of the system it runs on, so that it is tested everywhere."""

from __future__ import annotations

import re

DEVICES = re.compile(
    r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9\u00b9\u00b2\u00b3]) *(?=\.|$)", re.I
)
"""With any ending: `con.mp3` is the console too."""
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def allowed(name: str) -> bool:
    """
    Whether `name`, one part of a path without control characters, can be the name of a file.

    Windows drops a dot or space at the end without a word.
    """
    return not (DEVICES.match(name) or FORBIDDEN.search(name) or name.endswith((".", " ")))


def usable(name: str) -> str:
    """`name`, or one like it if no file can be called that."""
    device = DEVICES.match(name)
    return f"{name[: device.end()].rstrip()}_{name[device.end() :]}" if device else name


def same_file(name: str) -> str:
    """What two names have in common when they mean the same file in a folder."""
    return name.upper()
