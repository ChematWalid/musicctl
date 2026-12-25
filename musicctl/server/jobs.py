"""Commands that run in the background for a client."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from ..core.activity import new_id
from ..core.jobs import Job, current_job
from ..errors import UsageError
from ..events import Event

REPORT_EVERY = 20
"""Files between two reports of the progress."""

client_name: ContextVar[str] = ContextVar("musicctl_client", default="")


class ServerJob(Job):
    """A command started with `start`; what happens in it is published as events."""

    def __init__(self, ident: int, publish: Callable[[Event], None], title: str = "") -> None:
        super().__init__(waits=True, on_progress=self._progress, client=client_name.get())
        self.title, self.entry = title, new_id()
        self.ident = ident
        self.publish = publish
        self.thread: threading.Thread | None = None
        self.progress: Event | None = None
        self.envelope: dict[str, Any] | None = None

    def _progress(self, done: int, total: int, detail: str) -> None:
        progress = {"done": done, "total": total, "message": detail}
        if progress != self.progress:
            self.progress = progress
            self.publish({"type": "progress", "job": self.ident, **progress})


class Request(Job):
    """
    A command that a client waits for. When it first has to read the library, which takes a while, all
    clients hear how far it is.

    It can be cancelled until it holds the library. What has begun then is finished, so nothing is changed by half.
    """

    def __init__(self, publish: Callable[[Event], None]) -> None:
        super().__init__(on_progress=self._progress, client=client_name.get())
        self.publish = publish
        self._changes = False

    def begin_change(self) -> None:
        """From here on `cancel` does nothing. Raises `JobCancelled` if it came first."""
        with self._lock:
            self.check()
            self._changes = True

    def cancel(self) -> None:
        """Ask it to stop, unless its change has begun."""
        with self._lock:
            if not self._changes:
                super().cancel()

    @property
    def cancelled(self) -> bool:
        """Whether it was asked to stop in time."""
        return self._cancelled

    def _progress(self, done: int, total: int, detail: str) -> None:
        if done % REPORT_EVERY == 0:
            self.publish({"type": "reading", "done": done, "total": total})


class Requests:
    """The commands that run now and that their clients gave a name."""

    def __init__(self, publish: Callable[[Event], None]) -> None:
        self._publish = publish
        self._lock = threading.Lock()
        self._running: dict[str, Request] = {}

    @contextmanager
    def named(self, name: str) -> Iterator[Request]:
        """A new one that `cancel` finds by `name` as long as it runs ("": it does not)."""
        request = Request(self._publish)
        with self._lock:
            if name in self._running:
                raise UsageError(f"A request {name} is running already.")
            if name:
                self._running[name] = request
        try:
            yield request
        finally:
            with self._lock:
                self._running.pop(name, None)

    def cancel(self, name: str) -> bool:
        """Stop the one called `name`; false when it has ended or its change has begun."""
        with self._lock:
            request = self._running.get(name)
        if request is None:
            return False
        request.cancel()
        return request.cancelled


class JobLog(logging.Handler):
    """Publishes the log messages of one job, from INFO up."""

    def __init__(self, job: ServerJob) -> None:
        super().__init__(level=logging.INFO)
        self.job = job

    def emit(self, record: logging.LogRecord) -> None:
        """Publish `record` if it was logged by this job."""
        if current_job() is self.job:
            level, message = record.levelname.lower(), record.getMessage()
            self.job.publish({"type": "log", "job": self.job.ident, "level": level, "message": message})
