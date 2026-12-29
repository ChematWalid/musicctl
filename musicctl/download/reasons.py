"""Why another program failed, in one line for people. All that it printed goes to the log."""

from __future__ import annotations

import logging
import re

from ..errors import FullDiskError

log = logging.getLogger("musicctl")

TRACEBACK = "Traceback (most recent call last)"
_MODULES = re.compile(r"^(?:\w+\.)+(?=\w+(?::|$))")
"""Before the name of an exception."""
_NO_NEWS = re.compile(r"^(?:RuntimeError|Exception): (?=\S)")
"""Names of exceptions that say nothing that the text after them does not."""
_FULL = re.compile(
    r"\[Errno 28\]|: No space left on device|\[WinError 112\]|There is not enough space on the disk"
)


def look_for_full_disk(printed: str) -> None:
    """Raise `FullDiskError` when that is what a program `printed`."""
    if _FULL.search(printed):
        log.debug("The disk is full:\n%s", printed.strip())
        raise FullDiskError


def reason(printed: str, otherwise: str = "it does not say why") -> str:
    """
    The last line of `printed`, or the exception below the last traceback in it; `otherwise` when it is empty.

    The lines of a traceback are indented, or in a frame as spotDL draws it; that of the exception is neither.
    """
    lines = [line.strip("\r\n") for line in printed.splitlines() if line.strip()]
    if not lines:
        return otherwise
    log.debug("It printed:\n%s", printed.strip())
    starts = [number for number, line in enumerate(lines) if TRACEBACK in line]
    if not starts:
        return lines[-1].strip()
    raised = (line for line in lines[starts[-1] + 1 :] if re.match(r"\w", line))
    return _NO_NEWS.sub("", _MODULES.sub("", next(raised, otherwise))).strip()
