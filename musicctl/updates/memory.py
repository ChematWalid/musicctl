"""`<state_dir>/update/known.json`: what is remembered between two looks, and how the last update went."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.fsutil import atomic_write_text
from ..core.lock import brief_lock
from ..platform.processes import identity
from ..platform.reading import read_if_there, read_json_if_there
from .release import File, Release
from .versions import is_newer, is_version

log = logging.getLogger("musicctl")

FOLDER = "update"
FILENAME = "known.json"
ENDED = "ended"
"""Beside it: the code that the installer of Windows ended with."""
LOOK_EVERY = timedelta(hours=24)


@dataclass(frozen=True)
class Attempt:
    """An update that has begun. `process` is the identity of the program that does it."""

    version: str
    process: str

    @property
    def goes_on(self) -> bool:
        """Whether that program still runs."""
        words = self.process.split()
        return len(words) > 1 and identity(int(words[1])) == self.process


@dataclass(frozen=True)
class Known:
    """
    What the file has.

    Attributes:
        release: The newest one at the last look.
        checked: When that was, ISO 8601.
        skipped: The version that the user does not want to be told about.
        failed: Why the last update did not work, until the user has seen it.
        attempt: The last update, if nobody noted how it ended.
    """

    release: Release | None = None
    checked: str = ""
    skipped: str = ""
    failed: str = ""
    attempt: Attempt | None = None

    @property
    def is_due(self) -> bool:
        """Whether the last look is longer ago than `LOOK_EVERY`, or in the future."""
        if self.release is None or not self.checked:
            return True
        return not timedelta(0) <= datetime.now(UTC) - datetime.fromisoformat(self.checked) < LOOK_EVERY


def folder(state_dir: Path) -> Path:
    """Where all files of updates are."""
    return state_dir / FOLDER


def _understood(row: dict[str, Any]) -> Known:
    release, attempt = row["release"], row["attempt"]
    if release:
        files = {name: File(**about) for name, about in release["files"].items()}
        release = Release(**{**release, "files": files})
        if not is_version(release.version):
            raise ValueError("no version")
    if row["checked"] and datetime.fromisoformat(row["checked"]).tzinfo is None:
        raise ValueError("no time zone")
    return Known(**{**row, "release": release or None, "attempt": Attempt(**attempt) if attempt else None})


def load(state_dir: Path) -> Known:
    """What is remembered; nothing when the file is damaged, since GitHub can be asked again."""
    try:
        row = read_json_if_there(folder(state_dir) / FILENAME, None)
        return Known() if row is None else _understood(row)
    except (ValueError, TypeError, LookupError, AttributeError) as exc:
        log.debug("What was known about updates is damaged: %s", exc)
        return Known()


def change(state_dir: Path, work: Callable[[Known], Known]) -> Known:
    """Remember what `work` makes of what is known, and return it."""
    place = folder(state_dir)
    with brief_lock(place / "known.lock"):
        known = work(load(state_dir))
        atomic_write_text(place / FILENAME, json.dumps(asdict(known), ensure_ascii=False))
    return known


def failure(state_dir: Path, known: Known, installed: str) -> str:
    """Why the last update did not work ("" when it did, or still goes on)."""
    attempt = known.attempt
    if known.failed or attempt is None or attempt.goes_on or not is_newer(attempt.version, than=installed):
        return known.failed
    code = (read_if_there(folder(state_dir) / ENDED, "replace") or "").strip("\ufeff\r\n ")
    if code:
        logs = folder(state_dir) / attempt.version
        return f"The installer of musicctl {attempt.version} ended with {code}. What it did is in {logs}."
    return (
        f"The update to musicctl {attempt.version} was stopped before it was done. {installed} is still here."
    )
