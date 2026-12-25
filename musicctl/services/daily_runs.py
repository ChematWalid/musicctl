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

from ..core.damaged import DamagedFileError
from ..core.fsutil import atomic_write_text
from ..errors import MusicctlError
from ..platform.reading import read_json_if_there
from .daily_cleanup import KEEP

log = logging.getLogger("musicctl")

FILENAME = "daily.json"
HOLDS = "how the daily playlists were made"
LOST = (
    "musicctl no longer knows from what they were made. Their songs are kept, and those in no playlist too."
)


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
class Leaving:
    """
    A day whose playlist goes, or went, with songs to decide about.

    Attributes:
        until: The day on which the playlist went.
    """

    name: str
    made_on: date
    until: date
    files: tuple[str, ...]


@dataclass(frozen=True)
class Runs:
    """
    What the file has.

    Attributes:
        made: The runs, newest first.
        spared: Files that stayed when their day went.
        undecided: Days that went with songs of which something could not be known: they are looked at again.
    """

    made: tuple[Made, ...] = ()
    spared: frozenset[str] = frozenset()
    undecided: tuple[Leaving, ...] = ()

    def newest(self, name: str) -> Made | None:
        """The last run that made the playlist `name`."""
        return next((run for run in self.made if run.name == name), None)

    def joined(self, earlier: Runs) -> Runs:
        """
        The same with what only `earlier` knows, such as those of a backup.

        No song loses its protection: one that is spared in either is of no day in the other.
        """
        made = {(run.name, run.made_on): run for run in (*earlier.made, *self.made)}
        waiting = {(day.name, day.made_on): day for day in (*earlier.undecided, *self.undecided)}
        return Runs(tuple(made.values()), undecided=tuple(waiting.values())).given(
            self.spared | earlier.spared
        )

    def with_spared(self, files: Iterable[str]) -> Runs:
        """The same, and `files` stay too."""
        return replace(self, spared=self.spared | frozenset(files))

    def brought(self, files: Iterable[str]) -> frozenset[str]:
        """Those of `files` that a day had brought, as it names them: other capitals may be the same file."""
        wanted = {file.casefold() for file in files}
        days = (*(run.files or () for run in self.made), *(day.files for day in self.undecided))
        return frozenset(file for names in days for file in names if file.casefold() in wanted)

    def given(self, files: Collection[str]) -> Runs:
        """The same, and `files` are of no day any more, and stay."""
        theirs = self.brought(files)

        def without(names: Iterable[str]) -> tuple[str, ...]:
            return tuple(name for name in names if name not in theirs)

        made = (run if run.files is None else replace(run, files=without(run.files)) for run in self.made)
        days = (replace(day, files=without(day.files)) for day in self.undecided)
        return Runs(tuple(made), self.spared.union(files, theirs), tuple(day for day in days if day.files))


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


def _to_leaving(row: dict[str, Any]) -> Leaving:
    made_on, until = date.fromisoformat(row["made_on"]), date.fromisoformat(row["until"])
    return Leaving(str(row["name"]), made_on, until, tuple(map(str, row["files"])))


def parse(found: Any) -> Runs:
    """
    What the contents of the file say; an older one has only the runs.

    Raises:
        ValueError: If they are something else.
    """
    try:
        if isinstance(found, list):
            found = {"runs": found, "spared": []}
        rows, spared, undecided = found["runs"], found["spared"], found.get("undecided", [])
        made = sorted(map(_to_made, rows), key=lambda run: run.made_on, reverse=True)
        return Runs(tuple(made), frozenset(map(str, spared)), tuple(map(_to_leaving, undecided)))
    except (TypeError, LookupError, AttributeError) as exc:
        raise ValueError(f"unexpected contents: {exc!r}") from exc


def contents(runs: Runs) -> dict[str, Any]:
    """The reverse of `parse`."""
    return {
        "runs": [asdict(run) | {"made_on": run.made_on.isoformat()} for run in runs.made],
        "spared": sorted(runs.spared),
        "undecided": [
            asdict(day) | {"made_on": day.made_on.isoformat(), "until": day.until.isoformat()}
            for day in runs.undecided
        ],
    }


def read(state_dir: Path) -> Runs:
    """What is noted (nothing without the file). Raises `DamagedFileError` when it cannot be read."""
    path = state_dir / FILENAME
    try:
        return parse(read_json_if_there(path, []))
    except ValueError as exc:
        raise DamagedFileError(path, HOLDS, LOST, exc) from exc


def load(state_dir: Path) -> Runs:
    """The same for those who can do without: nothing, and a warning, when it cannot be read."""
    try:
        return read(state_dir)
    except MusicctlError as exc:
        log.warning("%s", exc)
        return Runs()


def write(state_dir: Path, runs: Runs) -> None:
    """Note `runs` instead of what the file has."""
    atomic_write_text(state_dir / FILENAME, json.dumps(contents(runs), ensure_ascii=False))


def change(state_dir: Path, work: Callable[[Runs], Runs]) -> bool:
    """Replace what is noted by what `work` makes of it. Returns False, with a warning, when that fails."""
    try:
        write(state_dir, work(read(state_dir)))
    except (MusicctlError, OSError) as exc:
        log.warning("What is known about the daily playlists stays as it was: %s", exc)
        return False
    return True


def never_pruned(state_dir: Path, exists: Callable[[str], bool]) -> frozenset[str]:
    """
    Files that stay although no playlist has them: spared and undecided ones, and those of a day that is there.

    Raises:
        MusicctlError: If it cannot be known.
    """
    runs = read(state_dir)
    names = {run.name for run in runs.made if exists(run.name)}
    there = [run for name in names if (run := runs.newest(name))]
    return runs.spared.union(*(run.files or () for run in there), *(day.files for day in runs.undecided))


def give_to_library(state_dir: Path, files: Collection[str]) -> None:
    """`files` were brought back by the user: from now on they are of no day, and stay."""
    change(state_dir, lambda runs: runs.given(files))


def chosen_by_user(state_dir: Path, files: Iterable[str]) -> None:
    """The user added `files` to the library, without a playlist: those that a day had brought are theirs now."""
    if theirs := load(state_dir).brought(files):
        give_to_library(state_dir, theirs)
