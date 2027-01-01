"""
Command output: text for humans, one JSON envelope for machines, nothing when quiet.

JSON mode prints exactly one object per invocation (after the command finishes):
`{"ok", "command", "data", "error", "meta"}` where `ok` is true when the exit code is 0,
`data` is the command's result, `error` is `{"type", "message", "exit_code", "action"}` or null, with the
`setting`, the `folder` or the `line` that it is about, and
`meta` carries the version, dry-run flag, any warnings logged during the run and what these lead to.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from .. import __version__
from ..actions import Action
from ..core.jobs import current_job
from ..core.messages import action_of
from ..errors import (
    BrokenConfigError,
    LineError,
    SettingError,
    TarabError,
    UnreadableError,
    UnusableFileError,
)
from .planned import Planned, describe


class _Collector(logging.Handler):
    """Collects the WARNING+ log messages of its job for the JSON envelope."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.actions: list[Action] = []
        self.error_action: Action = ""
        self.warning_action: Action = ""
        self.job = current_job()

    def emit(self, record: logging.LogRecord) -> None:
        """Those of another request of `tarab serve` are left out."""
        if current_job() is not self.job:
            return
        action = action_of(record)
        if record.levelno >= logging.ERROR:
            self.errors.append(record.getMessage())
            self.error_action = action
            return
        self.warnings.append(record.getMessage())
        self.warning_action = action
        if action and action not in self.actions:
            self.actions.append(action)


@dataclass
class Output:
    """Writes a command's result in the mode chosen on the command line."""

    json_mode: bool = False
    quiet: bool = False
    command: str = ""
    dry_run: bool = False
    data: Any = None
    message: str = ""
    result: str = ""
    """What came out in a few words, such as "12 new songs": the activity log puts it behind the title."""
    removed: list[dict[str, Any]] = field(default_factory=list)
    """Songs that went with a playlist, for the activity log: see `Entry.removed`."""
    missing: int = 0
    """Songs that could not be got, for the activity log: see `Entry.missing`."""
    only_missing: bool = False
    """Whether an exit code of 1 is only because of them."""
    none_got: bool = False
    """Whether several songs were tried and none came: for the activity log that is a failure at any exit code."""
    needs: str = ""
    """A program that is missing. Once it is there, the same command can run again and does nothing twice."""
    meta: dict[str, Any] = field(default_factory=dict)
    """More that the envelope tells about the result, besides its `data`."""
    _collector: _Collector = field(default_factory=_Collector, repr=False)

    def __post_init__(self) -> None:
        logging.getLogger("tarab").addHandler(self._collector)

    @property
    def shows_progress(self) -> bool:
        """Whether interactive progress bars are appropriate."""
        return not self.json_mode and not self.quiet

    def emit(self, payload: Any, message: str) -> None:
        """Record `payload` for the JSON envelope, or print `message` (unless quiet)."""
        self.message = message
        if self.json_mode:
            self.data = payload
        elif not self.quiet:
            print(message)

    def emit_text(self, payload: Any, text: str) -> None:
        """Like `emit` for a text that programs read: printed as it is, also when quiet."""
        if self.json_mode:
            self.data = payload
        else:
            sys.stdout.write(text)

    def emit_plan(self, payload: Any, changes: Iterable[Planned], more: str = "") -> None:
        """Like `emit` in a dry run: the changes are the message, then `more`; and `would` in the envelope's `meta`."""
        would = list(changes)
        self.meta["would"] = [asdict(change) for change in would]
        self.emit(payload, "\n".join(filter(None, [describe(would), more])))

    def problem(self) -> tuple[str, Action]:
        """The last error logged during the run, else the last warning ("" if there is none), and what helps."""
        logged = self._collector
        if logged.errors:
            return logged.errors[-1], logged.error_action
        return next(reversed(logged.warnings), ""), logged.warning_action

    def finish(self, exit_code: int, error: BaseException | None = None) -> None:
        """Print the JSON envelope, or in a dry run for humans say (on stderr) that it was one."""
        if self.json_mode:
            print(json.dumps(self.envelope(exit_code, error), indent=2, ensure_ascii=False, default=str))
            return
        logging.getLogger("tarab").removeHandler(self._collector)
        if self.dry_run and not self.quiet:
            print("Dry run: no playlist or file was changed.", file=sys.stderr)

    def envelope(self, exit_code: int, error: BaseException | None = None) -> dict[str, Any]:
        """The result as a JSON-ready object; ends the collection of warnings."""
        logging.getLogger("tarab").removeHandler(self._collector)
        failure = None
        if exit_code != 0:
            failure = {
                "type": type(error).__name__ if error else "ExitCode",
                "message": str(error) if error else self.problem()[0],
                "exit_code": exit_code,
                "action": error.action if isinstance(error, TarabError) else self._collector.error_action,
            }
            if isinstance(error, BrokenConfigError):
                failure |= {"message": error.sentence, "detail": error.detail}
            if isinstance(error, SettingError):
                failure |= {"setting": error.setting}
            if isinstance(error, LineError):
                failure |= {"line": error.line}
            if isinstance(error, UnreadableError | UnusableFileError):
                failure |= {"folder": error.folder}
        return {
            "ok": exit_code == 0,
            "command": self.command,
            "data": self.data,
            "error": failure,
            "meta": {
                "version": __version__,
                "dry_run": self.dry_run,
                "warnings": self._collector.warnings,
                "actions": self._collector.actions,
                "needs": self.needs,
                **self.meta,
            },
        }
