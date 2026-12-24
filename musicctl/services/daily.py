"""
The recommendation playlists for each day, "Monday Recommendation" and so on.

`<state_dir>/daily.json` says when each was made, from which songs, and what was recommended. A playlist
without an entry there comes from an older musicctl: then it is of the last such weekday before its file
changed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.activity import ActivityLog, Entry, Origin
from ..core.config import MusicConfig
from ..core.daily_names import NAMES, WEEKDAYS, daily_name
from ..core.store import PlaylistStore
from ..errors import SettingError
from .daily_cleanup import AFTER, KEEP, SPARE
from .daily_from import FORMS, MOST_PLAYED, parse
from .daily_runs import Made, Runs, load

MODES = ("ask", "auto", "off")
MAX_SIZE = 200
"""How many songs one of these playlists can have."""
VARIETY_DAYS = 7


@dataclass(frozen=True)
class DailySettings:
    """
    `[recommend]` in the config.

    Attributes:
        daily: What the window does when today's playlist is missing: ask, make it, or not mention it.
        daily_keep: How many of these playlists stay.
        daily_size: Songs in each.
        daily_after: What becomes of the songs of a day when its playlist goes, one of `AFTER`.
        daily_spare: Which of them stay all the same, some of `SPARE`.
        daily_trash_days: How long the others can be brought back.
        daily_days: The weekdays on which one is made.
        daily_from: What they are based on, see `daily_from.parse`.
    """

    daily: str = "ask"
    daily_keep: int = 7
    daily_size: int = 20
    daily_after: str = KEEP
    daily_spare: tuple[str, ...] = SPARE
    daily_trash_days: int = 30
    daily_days: tuple[str, ...] = WEEKDAYS
    daily_from: tuple[str, ...] = (MOST_PLAYED,)


@dataclass(frozen=True)
class DailyPlaylist:
    """One of them.

    Attributes:
        made_on: The day it is for.
        seeds: The songs it is based on (none: not known).
        reason: The same for people.
        tracks: How many songs it has now.
    """

    name: str
    weekday: str
    made_on: date
    seeds: tuple[str, ...]
    reason: str
    tracks: int


def _one(table: dict[str, Any], key: str, default: str, known: Sequence[str]) -> str:
    value = str(table.get(key, default))
    if value not in known:
        raise SettingError(f"recommend.{key}", f"must be {', '.join(known)}, not {value!r}")
    return value


def _some(table: dict[str, Any], key: str, default: tuple[str, ...], known: Sequence[str]) -> tuple[str, ...]:
    value = table.get(key, default)
    if not isinstance(value, list | tuple) or not set(value) <= set(known):
        raise SettingError(f"recommend.{key}", f"must be a list with some of: {', '.join(known)}")
    return tuple(value)


def _number(table: dict[str, Any], key: str, default: int, most: int | None) -> int:
    value = int(table.get(key, default))
    if value < 1 or (most is not None and value > most):
        limits = "1 or more" if most is None else f"from 1 to {most}"
        raise SettingError(f"recommend.{key}", f"must be {limits}")
    return value


def _basis(table: dict[str, Any]) -> tuple[str, ...]:
    value = table.get("daily_from", DailySettings.daily_from)
    if not isinstance(value, list | tuple):
        raise SettingError("recommend.daily_from", f"must be a list with some of: {FORMS}")
    try:
        parse(lines := tuple(map(str, value)))
    except ValueError as exc:
        raise SettingError("recommend.daily_from", f"cannot be used: {exc}") from exc
    return lines


def settings(cfg: MusicConfig) -> DailySettings:
    """The `[recommend]` table. Raises `SettingError` for a value that means nothing."""
    table, default = cfg.section("recommend"), DailySettings
    return DailySettings(
        _one(table, "daily", default.daily, MODES),
        _number(table, "daily_keep", default.daily_keep, len(NAMES)),
        _number(table, "daily_size", default.daily_size, MAX_SIZE),
        _one(table, "daily_after", default.daily_after, AFTER),
        _some(table, "daily_spare", default.daily_spare, SPARE),
        _number(table, "daily_trash_days", default.daily_trash_days, None),
        _some(table, "daily_days", default.daily_days, WEEKDAYS),
        _basis(table),
    )


def daily_playlists(store: PlaylistStore) -> list[DailyPlaylist]:
    """Those that exist, newest first."""
    runs = load(store.cfg.state_dir)
    found = []
    for name, weekday in NAMES.items():
        if not store.exists(name):
            continue
        run = runs.newest(name)
        changed = date.fromtimestamp(store.index_path(name).stat().st_mtime)
        since = (changed.weekday() - WEEKDAYS.index(weekday)) % len(WEEKDAYS)
        found.append(
            DailyPlaylist(
                name,
                weekday,
                run.made_on if run else changed - timedelta(days=since),
                run.seeds if run else (),
                run.reason if run else "",
                len(store.load(name)),
            )
        )
    return sorted(found, key=lambda daily: daily.made_on, reverse=True)


def is_due(store: PlaylistStore, now: datetime) -> bool:
    """Whether today is one of the chosen days, and has no playlist yet, nor one that the user saved."""
    name, today = daily_name(now.date()), now.date()
    if WEEKDAYS[today.weekday()] not in settings(store.cfg).daily_days:
        return False
    if is_saved(store.cfg.state_dir, today):
        return False
    return not any(d.name == name and d.made_on == today for d in daily_playlists(store))


def is_saved(state_dir: Path, day: date) -> bool:
    """Whether the user made the playlist of `day` an ordinary one."""
    return any(run.saved and run.made_on == day for run in load(state_dir).made)


def recent_songs(state_dir: Path, now: datetime) -> list[str]:
    """`Artist - Title` of what was recommended in the last `VARIETY_DAYS` days."""
    since = now.date() - timedelta(days=VARIETY_DAYS)
    return [song for run in load(state_dir).made if run.made_on >= since for song in run.songs]


def last_seeds(state_dir: Path) -> tuple[str, ...]:
    """The songs that the newest playlist started from."""
    before = next(iter(load(state_dir).made), None)
    return before.seeds if before else ()


def with_run(runs: Runs, made: Made) -> Runs:
    """`runs` and `made`, without those that nobody needs any more."""
    since = made.made_on - timedelta(days=VARIETY_DAYS)
    earlier = [run for run in runs.made if run.made_on != made.made_on]
    kept = [run for run in earlier if run.made_on >= since or run.name != made.name]
    return replace(runs, made=(_with_first_run(runs, made), *kept))


def _with_first_run(runs: Runs, made: Made) -> Made:
    """`made`, with the files of an earlier run of the same day."""
    first = runs.newest(made.name)
    if first is None or first.saved or (first.made_on, first.after) != (made.made_on, made.after):
        return made
    return replace(made, files=tuple(dict.fromkeys([*(first.files or ()), *(made.files or ())])))


def too_many(store: PlaylistStore, keep: int, newest: str) -> list[str]:
    """The oldest ones beyond `keep`, once `newest` is made."""
    others = [daily.name for daily in daily_playlists(store) if daily.name != newest]
    return others[keep - 1 :]


def last_run(state_dir: Path, origin: Origin | None = None) -> Entry | None:
    """How the last run went that `origin` started, or anyone (None: it is not in the log)."""
    runs = ActivityLog(state_dir).entries()
    mine = (run for run in runs if origin in (None, run.origin))
    return next((run for run in mine if "--daily" in run.command.split()), None)
