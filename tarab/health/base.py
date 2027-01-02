"""Check interface: inspect the library, report findings, optionally fix them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

from ..actions import Action
from ..app import App
from ..registry import Registry

Severity = Literal["error", "warning", "info"]


@dataclass(frozen=True)
class Finding:
    """
    One problem found by a check.

    Each leads somewhere: it has an `action`, a `song`, or `advice`, which also says what a repair does.

    Attributes:
        check: Name of the check that produced it.
        severity: `error` (broken), `warning` (degraded), `info` (worth knowing).
        message: Human-readable description.
        subject: What it is about (playlist, file...), used by `fix`.
        fixable: Whether `doctor --fix` can repair it.
        action: What helps.
        advice: The next step, or what the repair does, as whole sentences.
        setting: The key of the setting that it is about: the GUI opens the settings there.
        song: For a song that is missing, what `sync --json` says of it in `not_downloaded`.
    """

    check: str
    severity: Severity
    message: str
    subject: str = ""
    fixable: bool = False
    song: dict[str, str] | None = None
    action: Action = ""
    advice: str = ""
    setting: str = ""


@runtime_checkable
class Check(Protocol):
    """A health check.

    Attributes:
        name: Registry name.
        description: One line shown by `tarab doctor --list`.
    """

    name: str
    description: str

    def run(self, app: App) -> list[Finding]:
        """Inspect and report."""
        ...

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Repair fixable findings of this check; returns how many were fixed."""
        ...


CHECKS: Registry[Check] = Registry("health check", "tarab.checks")


class NoFix:
    """Mixin for report-only checks."""

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Nothing to repair automatically."""
        return 0
