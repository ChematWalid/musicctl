"""How far a move is, for people: songs, and the time that is left."""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path

from ...core.jobs import check_cancelled
from ...core.progress import StepProgress
from ...ui.plural import count, long_time

MEGABYTE = 1024**2
REPORT_SECONDS = 0.2
SURE_SECONDS = 5.0
"""Before that, nobody can tell how long it takes."""


class Meter:
    """Counts bytes and songs, and reports them in megabytes."""

    def __init__(self, files: Sequence[Path], progress: StepProgress, reads_back: bool) -> None:
        """With `reads_back`, each copy is read once more."""
        self.times = 2 if reads_back else 1
        self.sizes = {file: file.stat().st_size * self.times for file in files}
        self.total = sum(self.sizes.values())
        self.progress = progress
        self.done = self.before = self.finished = 0
        self.started = time.monotonic()
        self.next = 0.0

    def begin(self, file: Path) -> None:
        """`file` is next."""
        self.before = self.done
        self._report()

    def tick(self, size: int) -> None:
        """Some bytes more."""
        self.done += size
        self._report()

    def end(self, file: Path) -> None:
        """
        `file` is ready, however much of it had to be copied.

        A file that was counted already is only checked once more.
        """
        self.done = self.before
        if file in self.sizes:
            self.done += self.sizes.pop(file)
            self.finished += 1

    def _report(self) -> None:
        check_cancelled()
        if time.monotonic() < self.next:
            return
        self.next = time.monotonic() + REPORT_SECONDS
        total = max(1, self.total // MEGABYTE)
        songs = count(self.finished, "file")
        self.progress(min(total, self.done // MEGABYTE), total, f"{songs} ready{self._left()}")

    def _left(self) -> str:
        spent = time.monotonic() - self.started
        if spent < SURE_SECONDS or not self.done:
            return ""
        seconds = round(spent * max(0, self.total - self.done) / self.done)
        return f", about {long_time(seconds)} left" if seconds else ""
