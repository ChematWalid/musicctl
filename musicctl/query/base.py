"""
What a pipeline stage is, the registry of stages, and the state of one run.

To add a stage, write a function and decorate it with `@stage(...)` (plugins: entry-point group
`musicctl.stages`). The built-in ones are listed in `stages.py`.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal, NoReturn

from ..app import App
from ..core.config import MusicConfig
from ..core.lock import library_lock
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..registry import Registry
from ..services.place import Source
from ..smart.context import Candidate


@dataclass
class Run:
    """State of one pipeline run: services for stages, what its actions reported, and where its songs come from."""

    app: App
    dry_run: bool = False
    refresh: bool = True
    lock_timeout: float = 10.0
    show_progress: bool = False
    progress: StepProgress = no_progress
    reports: list[dict[str, Any]] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    exit_code: int = 0
    source: Source = field(default_factory=lambda: Source("query"))

    def __post_init__(self) -> None:
        self.ctx = self.app.context(self.progress)

    @property
    def cfg(self) -> MusicConfig:
        """Loaded configuration."""
        return self.app.cfg

    @property
    def store(self) -> PlaylistStore:
        """Playlist store."""
        return self.app.store

    @contextmanager
    def writing(self) -> Iterator[None]:
        """Hold the library lock (not in dry runs)."""
        if self.dry_run:
            yield
            return
        with library_lock(self.cfg.state_dir, timeout=self.lock_timeout):
            yield

    def report(self, action: str, message: str, playlist: str = "", **data: Any) -> None:
        """Record an action's result; a changed `playlist` is refreshed in the players."""
        self.reports.append({"action": action, **({"playlist": playlist} if playlist else {}), **data})
        self.messages.append(message)
        if playlist and self.refresh:
            self.app.refresh([playlist], dry_run=self.dry_run)

    def close(self) -> None:
        """Persist caches."""
        self.ctx.save()


StageFn = Callable[[argparse.Namespace, list[Candidate], Run], list[Candidate]]


@dataclass(frozen=True)
class Stage:
    """A pipeline stage.

    Attributes:
        kind: `source` starts a pipeline, `filter` and `action` need input, `either` may do both.
        configure: Declares arguments (None: the stage takes its text unparsed, as `args.text`).
        run: Gets the arguments, the incoming tracks and the run. Besides what `configure` declares,
            the arguments have `piped` (it has input) and `quoted` (the words that stood in quotes).
        interactive: Waits for the user, so `musicctl serve` refuses it without `--background`.
        takes_filter: It is followed by a filter (then `configure` is None), given as `args.filter`.
        takes_clauses: Clauses may follow its arguments without `|`: `from Liked limit 5`. Their
            keywords then end its arguments, so only choose it for a new stage.
        clauses: Each is a phrase that calls it as a clause (none: it is no clause).
    """

    kind: Literal["source", "filter", "action", "either"]
    help: str
    configure: Callable[[argparse.ArgumentParser], None] | None
    run: StageFn
    interactive: bool = False
    takes_filter: bool = False
    takes_clauses: bool = False
    clauses: tuple[str, ...] = ()

    @property
    def takes_text(self) -> bool:
        """It is followed by text that only the stage understands."""
        return self.configure is None and not self.takes_filter


STAGES: Registry[Stage] = Registry("pipeline stage", "musicctl.stages")


def clauses() -> dict[str, str]:
    """Clause words -> stage name. Raises `ValueError` when two stages have the same words."""
    found: dict[str, str] = {}
    for name, s in STAGES.items():
        for phrase in s.clauses:
            if found.setdefault(phrase, name) != name:
                raise ValueError(f"Duplicate clause: {phrase!r}")
    return found


class RaisingParser(argparse.ArgumentParser):
    """Raises `UsageError` instead of ending the process."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Without colour: Python 3.14 would put escape codes into the message."""
        super().__init__(*args, **kwargs)
        self.color = False

    def error(self, message: str) -> NoReturn:
        """Report a bad argument."""
        raise UsageError(f"{self.prog}: {message} ({' '.join(self.format_usage().split())})")


def stage(
    name: str,
    kind: Literal["source", "filter", "action", "either"],
    help_text: str,
    configure: Callable[[argparse.ArgumentParser], None] | None = lambda p: None,
    interactive: bool = False,
    takes_filter: bool = False,
    takes_clauses: bool = False,
    clauses: tuple[str, ...] = (),
) -> Callable[[StageFn], StageFn]:
    """Register the decorated function as stage `name` (see `Stage`)."""

    def decorator(fn: StageFn) -> StageFn:
        STAGES.register(
            name,
            Stage(kind, help_text, configure, fn, interactive, takes_filter, takes_clauses, clauses),
        )
        return fn

    return decorator
