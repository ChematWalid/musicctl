"""Terminal progress bar and ETA helpers for musicctl."""

from __future__ import annotations

import logging
import shutil
import sys
import time
import unicodedata

from ..core.jobs import report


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


CLEAR_LINE = "\r\x1b[2K"
PIPED_MIN_INTERVAL = 5.0
PIPED_MIN_STEP = 5.0

_active: ProgressTracker | None = None


def display_width(text: str) -> int:
    """Terminal columns used by `text` (East Asian wide characters take two, combining marks none)."""
    return sum(_columns(ch) for ch in text)


def _columns(ch: str) -> int:
    if unicodedata.category(ch) in ("Mn", "Me"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def fit(text: str, columns: int) -> str:
    """Cut `text` so it fits in `columns` terminal cells (a line that wraps cannot be redrawn)."""
    if display_width(text) <= columns:
        return text
    out, used = [], 0
    for ch in text:
        width = _columns(ch)
        if used + width > columns - 1:
            break
        out.append(ch)
        used += width
    return "".join(out) + "…"


class ProgressTracker:
    """
    One progress line redrawn in place on a terminal (cut to the terminal width so it never
    wraps); when stderr is piped, a plain line at most every 5 seconds or 5 percent.
    """

    def __init__(self, total: int = 1, enabled: bool = True) -> None:
        self.total = max(1, total)
        self.enabled = enabled
        self.start = time.monotonic()
        self.is_tty = sys.stderr.isatty()
        self.line = ""
        self._last_print = (-PIPED_MIN_STEP, -PIPED_MIN_INTERVAL)

    def _render(self, pct: float, detail: str, completed: int | None) -> str:
        elapsed = time.monotonic() - self.start
        eta_str = "--:--"
        if 5.0 <= pct < 100.0:
            eta_str = format_duration(max(0.0, elapsed * (100.0 / pct) - elapsed))
        elif pct >= 100.0:
            eta_str = "00:00"
        count_str = f" ({completed}/{self.total})" if completed is not None and self.total > 1 else ""
        width = 24 if shutil.get_terminal_size((100, 20)).columns >= 90 else 12
        line = f"[{render_bar(pct, width)}] {pct:5.1f}%{count_str} | ETA {eta_str} | elapsed {format_duration(elapsed)}"
        return f"{line} | {detail}" if detail else line

    def update(self, pct: float, detail: str = "", completed: int | None = None) -> None:
        """Redraw the line (terminal) or print it when enough has changed (pipe)."""
        global _active
        report(round(pct), 100, detail)
        if not self.enabled:
            return
        self.line = self._render(pct, detail, completed)
        if self.is_tty:
            _active = self
            self.redraw()
            return
        now = time.monotonic()
        last_pct, last_time = self._last_print
        if pct >= 100.0 or pct - last_pct >= PIPED_MIN_STEP or now - last_time >= PIPED_MIN_INTERVAL:
            sys.stderr.write(self.line + "\n")
            sys.stderr.flush()
            self._last_print = (pct, now)

    def redraw(self) -> None:
        """Repaint the current line in place."""
        columns = shutil.get_terminal_size((100, 20)).columns - 1
        sys.stderr.write(CLEAR_LINE + fit(self.line, columns))
        sys.stderr.flush()

    def finish(self, detail: str = "Done") -> None:
        """Draw the final 100% line and move to the next line."""
        global _active
        if not self.enabled:
            return
        self.update(100.0, detail=detail, completed=self.total if self.total > 1 else None)
        if self.is_tty:
            sys.stderr.write("\n")
            sys.stderr.flush()
            _active = None


class BarAwareHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Log handler that prints messages above an active progress bar instead of inside it."""

    def emit(self, record: logging.LogRecord) -> None:
        """Clear the bar, write the record on its own line, redraw the bar."""
        bar = _active
        if bar is not None:
            self.stream.write(CLEAR_LINE)
        super().emit(record)
        if bar is not None and bar is _active:
            bar.redraw()


class StepBar:
    """
    A `core.progress.StepProgress` that draws a `ProgressTracker` bar (percentage, elapsed, ETA).

    The bar appears on the first call, so operations that finish instantly print nothing.
    """

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.tracker: ProgressTracker | None = None

    def __call__(self, done: int, total: int, detail: str) -> None:
        report(done, total, detail)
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
