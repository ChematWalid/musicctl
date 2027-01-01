"""
Work that somebody watches and may cancel.

`tarab serve` runs each request as a `Job`. Code below it needs no reference to the job: progress
reports and child processes find it through a context variable. Outside `serve` there is no job and
everything here behaves like the standard library.

Cancelling takes effect at the next progress report, child process or lock attempt, and kills the
child processes that are running. Threads do not inherit context variables: use `JobThreads`.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from pathlib import Path
from typing import Any

from ..platform.processes import Family
from .progress import StepProgress, no_progress


class JobCancelled(KeyboardInterrupt):
    """The job was cancelled: Ctrl+C for one job, so `except Exception` does not swallow it."""


_current: ContextVar[Job | None] = ContextVar("tarab_job", default=None)


class Job:
    """One running command.

    Attributes:
        waits: Whether it waits for other jobs of this process as long as they need the library.
        client: The program that asked for it, as it calls itself.
        title: What that program calls it ("": the activity log has a title for each command).
        entry: The id that the activity log gives this run ("": it makes one).
    """

    title: str = ""
    entry: str = ""

    def __init__(
        self, waits: bool = False, on_progress: StepProgress = no_progress, client: str = ""
    ) -> None:
        self.waits = waits
        self.client = client
        self.on_progress = on_progress
        self._cancelled = False
        self._children: set[Popen] = set()
        self._lock = threading.RLock()

    def cancel(self) -> None:
        """Ask the job to stop, and kill its child processes."""
        with self._lock:
            self._cancelled = True
            for child in self._children:
                child.end()

    def check(self) -> None:
        """
        Raise `JobCancelled` once the job is cancelled.

        It waits for `cancel`, which first removes what the killed programs left behind.
        """
        with self._lock:
            if self._cancelled:
                raise JobCancelled("Cancelled.")

    def check_waiting(self) -> None:
        """`check` where it waits for a lock."""
        self.check()

    def begin_change(self) -> None:
        """The library is held, and its change begins. A job can be cancelled all the same: what is finished stays."""

    @contextmanager
    def active(self) -> Iterator[None]:
        """Make this the current job of the calling thread."""
        token = _current.set(self)
        try:
            yield
        finally:
            _current.reset(token)


def current_job() -> Job | None:
    """The job the calling code belongs to."""
    return _current.get()


def check_cancelled() -> None:
    """Raise `JobCancelled` if the current job was cancelled."""
    job = current_job()
    if job is not None:
        job.check()


def report(done: int, total: int, detail: str) -> None:
    """Tell the current job how far it is; raises `JobCancelled` if it was cancelled."""
    job = current_job()
    if job is not None:
        job.check()
        job.on_progress(done, total, detail)


class JobThreads(ThreadPoolExecutor):
    """A thread pool whose work belongs to the job that submits it."""

    def submit(self, fn: Any, /, *args: Any, **kwargs: Any) -> Future[Any]:
        """Schedule `fn` in a copy of the caller's context."""
        return super().submit(copy_context().run, fn, *args, **kwargs)


class Popen(subprocess.Popen[str]):
    """
    A child process (text mode) that ends, with the programs it started, when its job is cancelled.

    `writes_to` is a folder it adds files to: those it has not finished when it is killed are deleted.
    """

    def __init__(self, cmd: list[str], writes_to: Path | None = None, **options: Any) -> None:
        """The lock makes `cancel` either prevent the start or see the process."""
        options.setdefault("encoding", "utf-8")
        self._folder = writes_to
        self._family = Family()
        self._job = job = current_job()
        if job is None:
            super().__init__(cmd, **options)
            return
        with job._lock:
            job.check()
            self._before = set(os.listdir(writes_to)) if writes_to and writes_to.is_dir() else set()
            super().__init__(cmd, **self._family.options(options))
            self._family.adopt(self)
            job._children.add(self)

    def wait(self, timeout: float | None = None) -> int:
        """Like `subprocess.Popen.wait`, but the end of a killed process is not a result."""
        code = super().wait(timeout)
        if self._job is not None:
            with self._job._lock:
                self._job._children.discard(self)
            self._job.check()
        return code

    def end(self) -> None:
        """Kill it with all that it started."""
        if self.poll() is None:
            self._family.end(self._folder, self._before)


def run(
    cmd: list[str],
    input: str | None = None,
    capture_output: bool = False,
    timeout: float | None = None,
    **options: Any,
) -> subprocess.CompletedProcess[str]:
    """`subprocess.run` in text mode for programs that may take long, see `Popen`."""
    if input is not None:
        options["stdin"] = subprocess.PIPE
    if capture_output:
        options |= {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    with Popen(cmd, **options) as proc:
        try:
            out, err = proc.communicate(input, timeout)
        except BaseException:
            proc.kill()
            raise
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
