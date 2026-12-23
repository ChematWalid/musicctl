"""The Task Scheduler. Issue #40 fills this in."""

from __future__ import annotations

from ...errors import MusicctlError
from ..task import Task, TaskState

MISSING = "Timers do not work on Windows yet."


def enable(task: Task, at: str | None) -> None:
    """Turn a task on, at the time of day `at` (`HH:MM`)."""
    raise MusicctlError(MISSING)


def disable(task: Task) -> None:
    """Turn a task off, and remove it."""
    raise MusicctlError(MISSING)


def state(task: Task) -> TaskState:
    """How the task is doing."""
    raise MusicctlError(MISSING)


def started_by_timer() -> bool:
    """Whether a task started this command."""
    return False


def where_to_look(task: Task) -> str:
    """What tells why a steady task does not run."""
    raise MusicctlError(MISSING)


def print_old_timer() -> None:
    """The former `spotify-sync` never ran here."""
