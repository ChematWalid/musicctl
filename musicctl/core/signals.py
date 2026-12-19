"""Clean shutdown of long-running commands."""

from __future__ import annotations

import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager


@contextmanager
def on_stop(callback: Callable[[], object]) -> Iterator[None]:
    """Run `callback` on SIGTERM or Ctrl+C instead of dying. Main thread only."""
    signals = (signal.SIGTERM, signal.SIGINT)
    previous = [signal.signal(s, lambda *_: callback()) for s in signals]
    try:
        yield
    finally:
        for number, handler in zip(signals, previous, strict=True):
            signal.signal(number, handler)
