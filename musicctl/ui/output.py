"""
Command output: text for humans, one JSON envelope for machines, nothing when quiet.

JSON mode prints exactly one object per invocation (after the command finishes):
`{"ok", "command", "data", "error", "meta"}` where `ok` is true when the exit code is 0,
`data` is the command's result, `error` is `{"type", "message", "exit_code"}` or null, and
`meta` carries the version, dry-run flag and any warnings logged during the run.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from .. import __version__


class _Collector(logging.Handler):
    """Collects WARNING+ log messages for the JSON envelope."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        (self.errors if record.levelno >= logging.ERROR else self.warnings).append(record.getMessage())


@dataclass
class Output:
    """Writes a command's result in the mode chosen on the command line."""

    json_mode: bool = False
    quiet: bool = False
    command: str = ""
    dry_run: bool = False
    data: Any = None
    _collector: _Collector = field(default_factory=_Collector, repr=False)

    def __post_init__(self) -> None:
        if self.json_mode:
            logging.getLogger("musicctl").addHandler(self._collector)

    @property
    def shows_progress(self) -> bool:
        """Whether interactive progress bars are appropriate."""
        return not self.json_mode and not self.quiet

    def emit(self, payload: Any, message: str) -> None:
        """Record `payload` for the JSON envelope, or print `message` (unless quiet)."""
        if self.json_mode:
            self.data = payload
        elif not self.quiet:
            print(message)

    def finish(self, exit_code: int, error: BaseException | None = None) -> None:
        """Print the JSON envelope (JSON mode only)."""
        if not self.json_mode:
            return
        logging.getLogger("musicctl").removeHandler(self._collector)
        failure = None
        if exit_code != 0:
            message = str(error) if error else (self._collector.errors[-1] if self._collector.errors else "")
            failure = {
                "type": type(error).__name__ if error else "ExitCode",
                "message": message,
                "exit_code": exit_code,
            }
        envelope = {
            "ok": exit_code == 0,
            "command": self.command,
            "data": self.data,
            "error": failure,
            "meta": {"version": __version__, "dry_run": self.dry_run, "warnings": self._collector.warnings},
        }
        print(json.dumps(envelope, indent=2, ensure_ascii=False, default=str))
