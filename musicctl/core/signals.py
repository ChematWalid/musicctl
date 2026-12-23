"""Clean shutdown of long-running commands."""

from __future__ import annotations

import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from ..platform.processes import STOP_SIGNALS


@contextmanager
def on_stop(callback: Callable[[], object]) -> Iterator[None]:
    """Run `callback` on SIGTERM or Ctrl+C instead of dying. Main thread only."""
    previous = [signal.signal(s, lambda *_: callback()) for s in STOP_SIGNALS]
    try:
        yield
    finally:
        for number, handler in zip(STOP_SIGNALS, previous, strict=True):
            signal.signal(number, handler)
