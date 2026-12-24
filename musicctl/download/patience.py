"""YouTube refuses a computer that asks for much. A list of songs then waits, goes on more slowly, or leaves the rest."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta

from ..core.jobs import check_cancelled
from ..errors import MusicctlError
from ..ui.plural import count

log = logging.getLogger("musicctl")

WAITS = (30, 120, 300)
"""Seconds before each time that a list asks again."""
PAUSE = 5
"""Seconds before each song after the first refusal, as yt-dlp advises."""
_REFUSES = re.compile(
    r"confirm you.{1,3}re not a bot|HTTP Error 429|Too Many Requests"
    r"|content isn.{1,3}t available, try again later|rate-limited by YouTube",
    re.IGNORECASE,
)


class YouTubeRefusesError(MusicctlError):
    """YouTube sends nothing to this computer for now, which says nothing about the song."""

    action = "edit_settings"

    def __init__(self) -> None:
        super().__init__(
            "YouTube refuses downloads from this computer for now. "
            "Try again later, or choose your login for YouTube in the settings."
        )


class _Patience:
    def __init__(self) -> None:
        self.waits = list(WAITS)
        self.pause = 0
        self.over = False


_patience: ContextVar[_Patience | None] = ContextVar("musicctl_patience", default=None)


@contextmanager
def patient() -> Iterator[None]:
    """For a list of songs: a refusal is waited out in here, and after the last of `WAITS` nothing is asked any more."""
    token = _patience.set(_Patience())
    try:
        yield
    finally:
        _patience.reset(token)


def look_for_refusal(printed: str) -> None:
    """Raise `YouTubeRefusesError` when that is what a program `printed`."""
    if _REFUSES.search(printed):
        log.debug("YouTube refuses:\n%s", printed.strip())
        raise YouTubeRefusesError


def patiently[T](ask: Callable[[], T], tell: Callable[[str], None] = log.info) -> T:
    """What `ask` returns, which asks YouTube. `tell` gets what is waited for."""
    patience = _patience.get()
    if patience is None:
        return ask()
    if patience.over:
        raise YouTubeRefusesError
    _wait(patience.pause)
    while True:
        try:
            return ask()
        except YouTubeRefusesError:
            patience.pause = PAUSE
            patience.over = not patience.waits
            if patience.over:
                raise
            seconds = patience.waits.pop(0)
            tell(f"YouTube asks to wait: going on at {datetime.now() + timedelta(seconds=seconds):%H:%M}")
            _wait(seconds)


def _wait(seconds: int) -> None:
    for _ in range(seconds):
        check_cancelled()
        time.sleep(1)


def tell_left(songs: int) -> None:
    """Say once how many `songs` a list has left, instead of an error for each."""
    if songs:
        error = YouTubeRefusesError()
        log.warning("%s left. %s", count(songs, "song"), error, extra={"action": error.action})
