"""What musicctl has the system run by itself: turned on and off, and asked how it went."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..core.activity import Entry
from ..core.config import DEFAULT_CONFIG_PATH, MusicConfig
from ..core.lock import lock_holder
from ..core.own import own_command
from ..errors import NoTimersError, UsageError
from ..platform import timers as system
from ..platform.programs import find_program
from ..platform.task import Task
from . import daily
from .watch import LOCK_FILENAME as WATCH_LOCK

PHONE_LOCK = "phone.lock"


@dataclass(frozen=True)
class Timer:
    """One thing that the system runs, once a day or all the time.

    Attributes:
        unit: Its name for the system.
        command: What it runs, after `musicctl`.
        delay: How much later than planned it may start, so that not all timers start at once.
        instead: What to do where the system cannot run it.
        lock: Of a command that runs all the time: the file it locks, so that it runs only once.
        last_run: Finds its last run in the activity log, where one is written there.
    """

    unit: str
    description: str
    command: tuple[str, ...]
    instead: str
    delay: str = "20m"
    lock: str = ""
    last_run: Callable[[Path], Entry | None] = lambda state_dir: None


TIMERS = {
    "daily": Timer(
        "musicctl-daily-recommend",
        "Daily music recommendation playlist",
        ("--lock-timeout", "3600", "recommend", "--daily", "--if-due"),
        "`musicctl recommend --daily` makes the playlist of today.",
        last_run=lambda state_dir: daily.last_run(state_dir, "timer"),
    ),
    "watch": Timer(
        "musicctl-watch",
        "Count what players play",
        ("watch", "--wait"),
        "`musicctl watch` counts as long as it runs.",
        lock=WATCH_LOCK,
    ),
    "phone": Timer(
        "musicctl-phone",
        "Songs and playlists for the phone",
        ("phone", "serve", "--wait"),
        "`musicctl phone serve` answers the phone as long as it runs.",
        lock=PHONE_LOCK,
    ),
    "update": Timer(
        "musicctl-update",
        "Updates of musicctl",
        ("update", "install", "--if-idle"),
        "`musicctl update` looks for a new version and puts it in place.",
        delay="2h",
    ),
}


@dataclass(frozen=True)
class TimerStatus:
    """How a timer is doing; unknown values are None.

    Attributes:
        own: The user wrote it: what the settings say is added to it, its file stays.
        at: The time of day it is set to, if it is a plain one.
        next: When it runs next, ISO 8601.
        last: When it ran last.
        ok: Whether that worked; of one that runs all the time, whether the system has it running.
        nothing_yet: Why it had nothing to do when it ran last, as with a new user: it neither worked nor failed.
        running: Of one that runs all the time: it does its work now, whoever started it.
        elsewhere: It was not the system that started what is `running`.
        possible: Whether this computer can run it by itself at all.
    """

    name: str
    enabled: bool
    own: bool = False
    at: str | None = None
    next: str | None = None
    last: str | None = None
    ok: bool | None = None
    running: bool = False
    elsewhere: bool = False
    possible: bool = True
    nothing_yet: str | None = None


def _task(cfg: MusicConfig, timer: Timer) -> Task:
    program = find_program("musicctl")
    words = [program] if program else own_command()
    if cfg.path is not None and cfg.path != DEFAULT_CONFIG_PATH:
        words += ["-c", str(cfg.path)]
    return Task(timer.unit, timer.description, tuple(words), timer.command, timer.delay, bool(timer.lock))


@contextmanager
def _or_instead(timer: Timer) -> Iterator[None]:
    """Where the system cannot run it, the error also says what to do."""
    try:
        yield
    except NoTimersError as exc:
        raise NoTimersError(f"{exc} {timer.instead}") from exc


def enable(cfg: MusicConfig, name: str, at: str | None = None) -> TimerStatus:
    """
    Turn a timer on.

    Args:
        at: Time of day, `HH:MM` (default: the present one, else soon after midnight). None for one that
            runs all the time.

    Raises:
        UsageError: For a bad time.
        MusicctlError: If the system does not do it.
    """
    timer = TIMERS[name]
    if at is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise UsageError(f"--at is a time like 07:30, not {at!r}.")
    if at is not None and timer.lock:
        raise UsageError(f"{name} runs all the time, so it takes no --at.")
    with _or_instead(timer):
        system.enable(_task(cfg, timer), at)
    return status(cfg, name)


def disable(cfg: MusicConfig, name: str) -> TimerStatus:
    """Turn a timer off, and remove it if musicctl made it. Raises `MusicctlError` if the system refuses."""
    with _or_instead(TIMERS[name]):
        system.disable(_task(cfg, TIMERS[name]))
    return status(cfg, name)


def status(cfg: MusicConfig, name: str) -> TimerStatus:
    """
    How the timer is doing.

    Raises `NoTimersError` where the system has no timers, `MusicctlError` when it does not say it.

    Windows only knows that a run ended, so the log says whether it failed. No system knows that there was
    nothing to do yet.
    """
    timer = TIMERS[name]
    with _or_instead(timer):
        now = system.state(_task(cfg, timer))
    holder = lock_holder(cfg.state_dir, timer.lock) if timer.lock else None
    run = timer.last_run(cfg.state_dir)
    failed = run is not None and run.state == "failed"
    nothing_yet = run.summary if run is not None and run.state == "done" and run.action else None
    return TimerStatus(
        name,
        now.enabled,
        now.own,
        now.at,
        now.next,
        now.last,
        None if nothing_yet else now.ok and not failed,
        running=holder is not None,
        elsewhere=holder is not None and holder not in now.pids,
        nothing_yet=nothing_yet,
    )


def restart_steady(cfg: MusicConfig) -> list[str]:
    """
    Start again those that the system runs all the time and that run now, as with a new musicctl.

    Returns their names. Raises `MusicctlError` when the system refuses.
    """
    names = [name for name, timer in TIMERS.items() if timer.lock and runs(cfg, name)]
    found = [name for name in names if not (now := status(cfg, name)).elsewhere and now.enabled]
    for name in found:
        system.restart(_task(cfg, TIMERS[name]))
    return found


def runs(cfg: MusicConfig, name: str) -> bool:
    """Whether one that runs all the time does so now, whoever started it. The system is not asked."""
    return lock_holder(cfg.state_dir, TIMERS[name].lock) is not None


def where_to_look(cfg: MusicConfig, name: str) -> str:
    """What tells why a timer that runs all the time does not run."""
    return system.where_to_look(_task(cfg, TIMERS[name]))
