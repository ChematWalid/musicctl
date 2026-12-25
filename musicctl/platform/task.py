"""What `timers.py` has the system run, and how that goes."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    """A command that the system runs by itself.

    Attributes:
        name: Its name for the system.
        program: How musicctl is started.
        arguments: What follows; words without spaces.
        delay: How much later than planned it may start, so that not all tasks start at once.
        steady: It runs all the time, not once a day.
    """

    name: str
    description: str
    program: tuple[str, ...]
    arguments: tuple[str, ...]
    delay: str
    steady: bool


@dataclass(frozen=True)
class TaskState:
    """How a task is doing; unknown values are None.

    Attributes:
        own: The user wrote it: what the settings say is added to it, its file stays.
        at: The time of day it is set to, if it is a plain one.
        next: When it runs next, ISO 8601.
        last: When it ran last.
        ok: Whether that worked; of a steady one, whether the system has it running.
        pids: The processes of a steady one that the system has started, also those that they started.
    """

    enabled: bool
    own: bool = False
    at: str | None = None
    next: str | None = None
    last: str | None = None
    ok: bool | None = None
    pids: tuple[int, ...] = ()
