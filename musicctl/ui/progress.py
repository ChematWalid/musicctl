"""Terminal progress bar and ETA helpers for musicctl."""

from __future__ import annotations

import sys
import time


def format_duration(seconds: float) -> str:
    """Format seconds as MM:SS or HH:MM:SS."""
    sec = max(0, round(seconds))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def render_bar(pct: float, width: int = 24) -> str:
    clamped = max(0.0, min(100.0, pct))
    filled = round((clamped / 100.0) * width)
    return "█" * filled + "░" * (width - filled)


class ProgressTracker:
    """Single-line TTY progress display (falls back to plain lines when piped)."""

    def __init__(self, total: int = 1, enabled: bool = True) -> None:
        self.total = max(1, total)
        self.enabled = enabled
        self.start = time.monotonic()
        self.is_tty = sys.stderr.isatty()
        self._last_len = 0

    def update(self, pct: float, detail: str = "", completed: int | None = None) -> None:
        if not self.enabled:
            return
        elapsed = time.monotonic() - self.start
        eta_str = "--:--"
        if pct >= 5.0 and pct < 100.0:
            total_est = elapsed * (100.0 / pct)
            eta_str = format_duration(max(0.0, total_est - elapsed))
        elif pct >= 100.0:
            eta_str = "00:00"

        count_str = f" ({completed}/{self.total})" if completed is not None and self.total > 1 else ""
        bar = render_bar(pct)
        line = f"[{bar}] {pct:5.1f}%{count_str} | elapsed {format_duration(elapsed)} | ETA {eta_str}"
        if detail:
            line += f" | {detail}"

        if self.is_tty:
            pad = max(0, self._last_len - len(line))
            sys.stderr.write(f"\r{line}{' ' * pad}")
            sys.stderr.flush()
            self._last_len = len(line)
        else:
            sys.stderr.write(line + "\n")
            sys.stderr.flush()

    def finish(self, detail: str = "Done") -> None:
        if not self.enabled:
            return
        self.update(100.0, detail=detail, completed=self.total if self.total > 1 else None)
        if self.is_tty:
            sys.stderr.write("\n")
            sys.stderr.flush()


class StepBar:
    """
    A `core.progress.StepProgress` that draws a `ProgressTracker` bar (percentage, elapsed, ETA).

    The bar appears on the first call, so operations that finish instantly print nothing.
    """

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.tracker: ProgressTracker | None = None

    def __call__(self, done: int, total: int, detail: str) -> None:
        if not self.enabled or total <= 0:
            return
        if self.tracker is None:
            self.tracker = ProgressTracker(total=total, enabled=True)
        self.tracker.total = max(1, total)
        self.tracker.update(done / total * 100.0, detail=detail, completed=done)

    def finish(self, detail: str = "Done") -> None:
        """End the bar's line if one was drawn."""
        if self.tracker is not None:
            self.tracker.finish(detail)
            self.tracker = None
