"""
The recommendation playlists for each day, "Monday Recommendation" and so on.

`<state_dir>/daily.json` says when each was made, from which songs, and what was recommended. A playlist
without an entry there comes from an older musicctl: then it is of the last such weekday before its file
changed.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..core.activity import ActivityLog, Entry
from ..core.config import MusicConfig
from ..core.daily_names import NAMES, WEEKDAYS, daily_name
from ..core.fsutil import atomic_write_text
from ..core.store import PlaylistStore
from ..errors import MusicctlError
from ..platform.reading import read_text
from .recommend import most_played, pick_seeds

log = logging.getLogger("musicctl")

FILENAME = "daily.json"
MODES = ("ask", "auto", "off")
MAX_SIZE = 200
"""How many songs one of these playlists can have."""
SEEDS = 5
VARIETY_DAYS = 7


@dataclass(frozen=True)
class DailySettings:
    """
    `[recommend]` in the config.

    Attributes:
        daily: What the window does when today's playlist is missing: ask, make it, or not mention it.
        daily_keep: How many of these playlists stay.
        daily_size: Songs in each.
    """

    daily: str = "ask"
    daily_keep: int = 7
    daily_size: int = 20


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


def settings(cfg: MusicConfig) -> DailySettings:
    """The `[recommend]` table. Raises `ValueError` for a value that means nothing."""
    table = cfg.section("recommend")
    found = DailySettings(
        str(table.get("daily", DailySettings.daily)),
        int(table.get("daily_keep", DailySettings.daily_keep)),
        int(table.get("daily_size", DailySettings.daily_size)),
    )
    if found.daily not in MODES:
        raise ValueError(f"Config key recommend.daily must be {', '.join(MODES)}, not {found.daily!r}")
    if not 1 <= found.daily_keep <= len(NAMES):
        raise ValueError("Config key recommend.daily_keep must be from 1 to 7: there is one for each weekday")
    if not 1 <= found.daily_size <= MAX_SIZE:
        raise ValueError(f"Config key recommend.daily_size must be from 1 to {MAX_SIZE}")
    return found


@dataclass(frozen=True)
class _Made:
    """What is remembered of one run."""

    name: str
    made_on: date
    seeds: tuple[str, ...]
    reason: str
    songs: tuple[str, ...]


def _made(state_dir: Path) -> list[_Made]:
    """The runs of the last days, newest first."""
    path = state_dir / FILENAME
    try:
        rows = json.loads(read_text(path))
        found = [
            _Made(
                str(row["name"]),
                date.fromisoformat(row["made_on"]),
                tuple(map(str, row["seeds"])),
                str(row["reason"]),
                tuple(map(str, row["songs"])),
            )
            for row in rows
        ]
    except FileNotFoundError:
        return []
    except (ValueError, TypeError, LookupError) as exc:
        log.warning("Ignoring %s: %s", path, exc)
        return []
    return sorted(found, key=lambda made: made.made_on, reverse=True)


def daily_playlists(store: PlaylistStore) -> list[DailyPlaylist]:
    """Those that exist, newest first."""
    runs = _made(store.cfg.state_dir)
    found = []
    for name, weekday in NAMES.items():
        if not store.exists(name):
            continue
        run = next((run for run in runs if run.name == name), None)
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
    """Whether today's playlist does not exist, or is that of another week."""
    name = daily_name(now.date())
    return not any(d.name == name and d.made_on == now.date() for d in daily_playlists(store))


def recent_songs(state_dir: Path, now: datetime) -> list[str]:
    """`Artist - Title` of what was recommended in the last `VARIETY_DAYS` days."""
    since = now.date() - timedelta(days=VARIETY_DAYS)
    return [song for run in _made(state_dir) if run.made_on >= since for song in run.songs]


def choose_seeds(store: PlaylistStore, history_source: str) -> tuple[list[str], str]:
    """
    The songs to start from, others than the last time, and why.

    Raises:
        MusicctlError: If nothing was played yet and there is no playlist either.
    """
    before = next(iter(_made(store.cfg.state_dir)), None)
    avoid = before.seeds if before else ()
    if seeds := most_played(store, SEEDS, history_source, avoid):
        return seeds, f"Because you play {names_of_artists(seeds)} a lot"
    if seeds := pick_seeds(store, [], [], False, SEEDS, history_source, avoid):
        return seeds, f"Based on {names_of_artists(seeds)} in your playlists"
    raise MusicctlError("There is nothing to start from yet: play some music first.")


def names_of_artists(seeds: Sequence[str]) -> str:
    """At most three artists of `Artist - Title` texts, as in a sentence ("" without any)."""
    names = list(dict.fromkeys(seed.partition(" - ")[0].split(",")[0].strip() for seed in seeds))[:3]
    return " and ".join(filter(None, (", ".join(names[:-1]), *names[-1:])))


def remember(
    cfg: MusicConfig, name: str, day: date, why: tuple[list[str], str], songs: Sequence[str]
) -> None:
    """Note that the playlist `name` was made for `day` from `(seeds, reason)`; `songs` were recommended."""
    seeds, reason = why
    since = day - timedelta(days=VARIETY_DAYS)
    earlier = [run for run in _made(cfg.state_dir) if run.made_on != day]
    kept = [run for run in earlier if run.made_on >= since or run.name != name]
    rows: list[dict[str, Any]] = [
        asdict(run) | {"made_on": run.made_on.isoformat()}
        for run in (_Made(name, day, tuple(seeds), reason, tuple(songs)), *kept)
    ]
    atomic_write_text(cfg.state_dir / FILENAME, json.dumps(rows, ensure_ascii=False))


def too_many(store: PlaylistStore, keep: int) -> list[str]:
    """The oldest ones beyond `keep`."""
    return [daily.name for daily in daily_playlists(store)[keep:]]


def last_run(state_dir: Path) -> Entry | None:
    """How the last run went, whoever started it (None: it is not in the log)."""
    runs = ActivityLog(state_dir).entries()
    return next((run for run in runs if "--daily" in run.command.split()), None)
