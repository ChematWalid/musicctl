"""Whether an update would disturb something now."""

from __future__ import annotations

from ..core.activity import ActivityLog
from ..core.config import MusicConfig
from ..core.lock import DOWNLOADS_FILENAME, LOCK_FILENAME, lock_holder
from ..platform.former import NAME as FORMER
from ..platform.processes import running
from ..platform.release import gui
from ..services.control import anything_plays

COMMAND = "update"
"""An update does not wait for itself."""
LONGEST_RUN = 24 * 3600
"""Seconds. Not every system can tell that a program was killed; what changes the library also has a lock."""


def what_runs(cfg: MusicConfig) -> str:
    """What Tarab does now besides an update, for people ("": nothing)."""
    for entry in ActivityLog(cfg.state_dir).entries():
        still_runs = entry.state == "running" and entry.seconds < LONGEST_RUN
        if still_runs and COMMAND not in entry.command.split():
            return entry.title
    changes = any(lock_holder(cfg.state_dir, name) for name in (LOCK_FILENAME, DOWNLOADS_FILENAME))
    return "A change of the library" if changes else ""


def gui_is_open() -> bool:
    """Whether the GUI of this user runs. One that was opened before an update can have the former name."""
    return any(running(f"{name}-gui{gui().suffix}") for name in ("tarab", FORMER))


def why_not_idle(cfg: MusicConfig) -> str:
    """Why this is no moment for an update that nobody asked for ("": it is)."""
    if gui_is_open():
        return "The GUI is open."
    if runs := what_runs(cfg):
        return f"Tarab is busy: {runs}."
    return "Music plays." if anything_plays(cfg) else ""
