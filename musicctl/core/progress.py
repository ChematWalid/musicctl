"""Progress reporting interface for long operations (rendered by `ui.progress`)."""

from __future__ import annotations

from collections.abc import Callable

type StepProgress = Callable[[int, int, str], None]
"""Called as `progress(done, total, detail)` after each unit of work."""


def no_progress(done: int, total: int, detail: str) -> None:
    """Default `StepProgress` that reports nothing."""
