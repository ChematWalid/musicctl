"""`<state_dir>/update/known.json`: what is remembered between two looks, and how the last update went."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.fsutil import atomic_write_text
from ..core.lock import brief_lock
from ..platform.processes import identity
from ..platform.reading import read_if_there, read_json_if_there
from ..platform.release import SETUP
from .release import File, Release
from .source import page
from .versions import is_newer, is_version

log = logging.getLogger("musicctl")

FOLDER = "update"
FILENAME = "known.json"
ENDED = "ended"
"""Beside it: the code that the installer of Windows ended with, or why it did not start."""
LOOK_EVERY = timedelta(hours=24)
PAUSES = (timedelta(hours=20), timedelta(days=3), timedelta(days=7))
"""How long an update that nobody asked for waits after each failure. After one more it is not tried again."""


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
class Tried:
    """How often a version was put in place without being asked for, and when the last time was, ISO 8601."""

    version: str
    times: int
    last: str


@dataclass(frozen=True)
class Own:
    """What was new in a version that ran here ("": GitHub did not say), and when that was asked, ISO 8601."""

    version: str
    notes: str
    asked: str


def _is_long_ago(moment: str) -> bool:
    """Whether `moment` is longer ago than `LOOK_EVERY`, or in the future."""
    return not timedelta(0) <= datetime.now(UTC) - datetime.fromisoformat(moment) < LOOK_EVERY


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
        tried: What `update.mode` auto has done for a version.
        own: The notes of the version that runs, when `release` is another one.
    """

    release: Release | None = None
    checked: str = ""
    skipped: str = ""
    failed: str = ""
    attempt: Attempt | None = None
    tried: Tried | None = None
    own: Own | None = None

    @property
    def is_due(self) -> bool:
        """Whether the last look is longer ago than `LOOK_EVERY`, or in the future."""
        return self.release is None or not self.checked or _is_long_ago(self.checked)

    def notes_of(self, version: str) -> str:
        """What was new in `version` ("": not known)."""
        return next((it.notes for it in (self.release, self.own) if it and it.version == version), "")

    def may_ask_for_notes_of(self, version: str) -> bool:
        """Whether nobody has asked GitHub for them since `LOOK_EVERY`."""
        if self.release and self.release.version == version:
            return False
        return self.own is None or self.own.version != version or _is_long_ago(self.own.asked)


def folder(state_dir: Path) -> Path:
    """Where all files of updates are."""
    return state_dir / FOLDER


def _understood(row: dict[str, Any]) -> Known:
    release, attempt, tried = row["release"], row["attempt"], row.get("tried")
    own = row.get("own")
    if release:
        files = {name: File(**about) for name, about in release["files"].items()}
        release = Release(**{**release, "files": files})
        if not is_version(release.version):
            raise ValueError("no version")
    times = [time for time in (row["checked"], tried and tried["last"], own and own["asked"]) if time]
    if any(datetime.fromisoformat(time).tzinfo is None for time in times):
        raise ValueError("no time zone")
    parts = {
        "attempt": Attempt(**attempt) if attempt else None,
        "tried": Tried(**tried) if tried else None,
        "own": Own(**own) if own else None,
    }
    return Known(**{**row, "release": release or None, **parts})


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


def once_more(known: Known, version: str) -> Known:
    """`version` is put in place now, without being asked for."""
    before = known.tried.times if known.tried and known.tried.version == version else 0
    now = datetime.now(UTC).isoformat(timespec="seconds")
    return replace(known, tried=Tried(version, before + 1, now))


def why_not_again(known: Known, version: str) -> str:
    """Why `version` is not put in place without being asked for, after it did not work ("": it may be)."""
    tried = known.tried
    if tried is None or tried.version != version:
        return ""
    if tried.times > len(PAUSES):
        return f"musicctl {version} was tried {tried.times} times: only `musicctl update` tries it again."
    waited = datetime.now(UTC) - datetime.fromisoformat(tried.last)
    if timedelta(0) <= waited < PAUSES[tried.times - 1]:
        return f"musicctl {version} did not go in place, and is tried again later."
    return ""


def _by_hand(version: str) -> str:
    return f"You can get the installer and start it yourself: {page(version)}"


def not_started(version: str, why: str) -> str:
    """What the user is told when Windows does not let the installer start."""
    reason = " ".join(why.split()).rstrip(".")
    return f"Windows did not start the installer of musicctl {version}: {reason}. {_by_hand(version)}"


def failure(state_dir: Path, known: Known, installed: str) -> str:
    """Why the last update did not work ("" when it did, or still goes on)."""
    attempt = known.attempt
    if known.failed or attempt is None or attempt.goes_on or not is_newer(attempt.version, than=installed):
        return known.failed
    version = attempt.version
    ended = (read_if_there(folder(state_dir) / ENDED, "replace") or "").strip("\ufeff\r\n ")
    if ended.lstrip("-").isdecimal():
        logs = folder(state_dir) / version
        what_to_do = f"Try again, or get it yourself: {page(version)}"
        for_help = f"It ended with {ended}. What it did is in {logs}."
        return f"The installer of musicctl {version} did not finish. {what_to_do}\n{for_help}"
    if ended:
        return not_started(version, ended)
    stopped = f"The update to musicctl {version} was stopped before it was done. {installed} is still here."
    return f"{stopped} {_by_hand(version)}" if SETUP else stopped
