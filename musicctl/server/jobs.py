"""Commands that run in the background for a client."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from ..core.activity import new_id
from ..core.jobs import Job, current_job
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
    """

    def __init__(self, publish: Callable[[Event], None]) -> None:
        super().__init__(on_progress=self._progress, client=client_name.get())
        self.publish = publish

    def _progress(self, done: int, total: int, detail: str) -> None:
        if done % REPORT_EVERY == 0:
            self.publish({"type": "reading", "done": done, "total": total})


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
