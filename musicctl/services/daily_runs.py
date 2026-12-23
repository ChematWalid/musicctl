"""
`<state_dir>/daily.json`: when each daily playlist was made, from what, and which files its run downloaded.

It also names the songs that stayed when their day went, for as long as the file exists. So one that cannot be
read is never written over.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Collection, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

from ..core.fsutil import atomic_write_text
from ..errors import MusicctlError
from ..platform.reading import read_json_if_there
from .daily_cleanup import KEEP

log = logging.getLogger("musicctl")

FILENAME = "daily.json"


@dataclass(frozen=True)
class Made:
    """
    What is remembered of one run.

    Attributes:
        songs: What was recommended, as `Artist - Title`.
        files: What it downloaded itself (None: an older musicctl did not note it).
        after: What `[recommend] daily_after` was then.
        saved: Whether the user made the day an ordinary playlist.
    """

    name: str
    made_on: date
    seeds: tuple[str, ...]
    reason: str
    songs: tuple[str, ...]
    files: tuple[str, ...] | None = None
    after: str = KEEP
    saved: bool = False


@dataclass(frozen=True)
class Runs:
    """
    What the file has.

    Attributes:
        made: The runs, newest first.
        spared: Files that stayed when their day went.
    """

    made: tuple[Made, ...] = ()
    spared: frozenset[str] = frozenset()

    def newest(self, name: str) -> Made | None:
        """The last run that made the playlist `name`."""
        return next((run for run in self.made if run.name == name), None)

    def with_spared(self, files: Iterable[str]) -> Runs:
        """The same, and `files` stay too."""
        return replace(self, spared=self.spared | frozenset(files))


def _to_made(row: dict[str, Any]) -> Made:
    files = row.get("files")
    return Made(
        str(row["name"]),
        date.fromisoformat(row["made_on"]),
        tuple(map(str, row["seeds"])),
        str(row["reason"]),
        tuple(map(str, row["songs"])),
        None if files is None else tuple(map(str, files)),
        str(row.get("after", KEEP)),
        bool(row.get("saved", False)),
    )


def read(state_dir: Path) -> Runs:
    """What is noted (nothing without the file). Raises `MusicctlError` when it cannot be read."""
    path = state_dir / FILENAME
    try:
        found = read_json_if_there(path, [])
        rows, spared = (found, []) if isinstance(found, list) else (found["runs"], found["spared"])
        made = sorted(map(_to_made, rows), key=lambda run: run.made_on, reverse=True)
        return Runs(tuple(made), frozenset(map(str, spared)))
    except (ValueError, TypeError, LookupError, AttributeError) as exc:
        raise MusicctlError(f"Cannot read {path}: {exc}. Fix it, or move it away.") from exc


def load(state_dir: Path) -> Runs:
    """The same for those who can do without: nothing, and a warning, when it cannot be read."""
    try:
        return read(state_dir)
    except MusicctlError as exc:
        log.warning("%s", exc)
        return Runs()


def change(state_dir: Path, work: Callable[[Runs], Runs]) -> bool:
    """Replace what is noted by what `work` makes of it. Returns False, with a warning, when that fails."""
    try:
        runs = work(read(state_dir))
        rows = [asdict(run) | {"made_on": run.made_on.isoformat()} for run in runs.made]
        text = json.dumps({"runs": rows, "spared": sorted(runs.spared)}, ensure_ascii=False)
        atomic_write_text(state_dir / FILENAME, text)
    except (MusicctlError, OSError) as exc:
        log.warning("What is known about the daily playlists stays as it was: %s", exc)
        return False
    return True


def never_pruned(state_dir: Path, exists: Callable[[str], bool]) -> frozenset[str]:
    """
    Files that stay although no playlist has them: spared ones, and those of a day that is still there.

    Raises:
        MusicctlError: If it cannot be known.
    """
    runs = read(state_dir)
    names = {run.name for run in runs.made if exists(run.name)}
    there = [run for name in names if (run := runs.newest(name))]
    return runs.spared.union(*(run.files or () for run in there))


def give_to_library(state_dir: Path, files: Collection[str]) -> None:
    """`files` were brought back by the user: from now on they are of no day, and stay."""

    def without(run: Made) -> Made:
        kept = None if run.files is None else tuple(file for file in run.files if file not in files)
        return replace(run, files=kept)

    change(state_dir, lambda runs: Runs(tuple(map(without, runs.made)), runs.spared.union(files)))
