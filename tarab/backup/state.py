"""The state files in a backup: checked, and merged with those of this machine."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from ..core.favourites import FILENAME as FAVOURITES
from ..core.merged import FILENAME as MERGED
from ..core.playlist_covers import FILENAME as COVERS
from ..core.playlist_covers import checked_images
from ..history.journal import FILENAMES as PLAYS
from ..services import daily_runs
from ..services.suggestions import DISMISSED
from .layout import (
    INDEX,
    PINS,
    SCROBBLES,
    name_problem,
)

log = logging.getLogger("tarab")


def _favourites(data: Any) -> list[Any]:
    if not isinstance(data, list) or not all(isinstance(name, str) for name in data):
        raise ValueError("not a list of names")
    return data


def _dismissed(data: Any) -> list[Any]:
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError("not a list of songs")
    return data


def _daily(data: Any) -> dict[str, Any]:
    """The files it names are moved to the trash one day, so each has to be one in Tracks/."""
    runs = daily_runs.parse(data)
    days = [*(run.files or () for run in runs.made), *(day.files for day in runs.undecided)]
    _check_songs([*runs.spared, *(file for files in days for file in files)])
    return daily_runs.contents(runs)


CHECKS: dict[str, Callable[[Any], Any]] = {
    FAVOURITES: _favourites,
    COVERS: checked_images,
    DISMISSED: _dismissed,
    daily_runs.FILENAME: _daily,
}
"""Of the files that need more than an object with names of songs."""


def _check_songs(filenames: list[Any]) -> None:
    for filename in filenames:
        if not isinstance(filename, str) or name_problem(filename):
            raise ValueError(f"invalid song name {filename!r}")


def parse_state(name: str, text: str) -> Any:
    """
    Parsed state file.

    Raises:
        ValueError: If it is not what belongs there, or names a file outside Tracks/.
    """
    if name in PLAYS:
        return parse_plays(text)
    data = json.loads(text)
    if name in CHECKS:
        return CHECKS[name](data)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    filenames: list[Any] = []
    if name == INDEX:
        filenames = list(data.values())
    elif name == MERGED:
        filenames = [*data, *data.values()]
    elif name == PINS:
        if not all(isinstance(p, dict) for pins in data.values() for p in pins):
            raise ValueError("unexpected contents")
        filenames = [p.get("file") for pins in data.values() for p in pins]
    elif name == SCROBBLES:
        for stamp in data.values():
            datetime.fromisoformat(str(stamp))
    _check_songs(filenames)
    return data


def parse_local(name: str, text: str) -> Any:
    """
    The state file of this machine, to be merged; names of songs are not looked at.

    Raises:
        ValueError: If it is damaged.
    """
    if name in PLAYS or name in CHECKS:
        return parse_state(name, text)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def parse_plays(text: str) -> dict[str, Any]:
    """The readable lines of a file of plays, as keys, so that merging two journals drops repeats."""
    plays = {}
    for line in filter(None, text.split("\n")):
        try:
            datetime.fromisoformat(json.loads(line)["played_at"])
        except (ValueError, TypeError, KeyError):
            log.warning("Skipping an unreadable play")
            continue
        plays[line] = True
    return plays


def _joined_songs(local: list[dict[str, Any]], archived: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return list({str(row.get("url")): row for row in (*local, *archived)}.values())


def _joined_days(local: Any, archived: Any) -> dict[str, Any]:
    return daily_runs.contents(daily_runs.parse(local).joined(daily_runs.parse(archived)))


JOINED: dict[str, Callable[[Any, Any], Any]] = {
    FAVOURITES: lambda local, archived: sorted({*local, *archived}),
    DISMISSED: _joined_songs,
    daily_runs.FILENAME: _joined_days,
}


def merge_state(name: str, local: Any, archived: Any, playlists: dict[str, Any]) -> Any:
    """
    Archived values win; entries only this machine has are kept.

    Of the cursors the later position counts: an older one would send the same plays twice. Pins of a restored
    playlist belong to it, also when it had none.
    """
    if name in JOINED:
        return JOINED[name](local, archived)
    if name == SCROBBLES:
        newest = {
            k: max(local[k], archived[k], key=lambda s: datetime.fromisoformat(str(s)))
            for k in local.keys() & archived.keys()
        }
        return {**local, **archived, **newest}
    if name == PINS:
        return {**{k: v for k, v in local.items() if k not in playlists}, **archived}
    return _deep_merge(local, archived)


def _deep_merge(local: dict[str, Any], archived: dict[str, Any]) -> dict[str, Any]:
    merged = {**local, **archived}
    for key in local.keys() & archived.keys():
        if isinstance(local[key], dict) and isinstance(archived[key], dict):
            merged[key] = _deep_merge(local[key], cast("dict[str, Any]", archived[key]))
    return merged
