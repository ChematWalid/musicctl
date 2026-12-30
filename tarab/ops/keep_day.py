"""Making a daily playlist an ordinary one, which the next one does not replace."""

from __future__ import annotations

from dataclasses import replace

from ..app import App
from ..core.daily_names import NAMES
from ..errors import UsageError
from ..services import daily_runs
from ..services.daily import DailyPlaylist, daily_playlists
from ..services.daily_runs import Runs
from ..services.recommend import next_available_playlist_name
from .playlists import rename


def find_day(app: App, wanted: str) -> DailyPlaylist:
    """The daily playlist of the weekday or name `wanted` ("": the newest). Raises `UsageError`."""
    found = daily_playlists(app.store)
    names = {name.casefold(): name for name in NAMES} | {day.casefold(): name for name, day in NAMES.items()}
    name = names.get(wanted.casefold())
    day = next((day for day in found if not wanted or day.name == name), None)
    if day is None:
        there = ", ".join(day.weekday for day in found) or "none"
        raise UsageError(f"There is no daily playlist {wanted!r}. Those that are there: {there}.")
    return day


def keep_day(app: App, day: DailyPlaylist, new_name: str, dry_run: bool) -> str:
    """
    Give `day` a name of its own ("": one with its date); its songs belong to the library then.

    Raises:
        UsageError: If the name is taken or unusable.
    """
    dated = f"Recommendations {day.made_on.isoformat()}"
    old, new = rename(app, day.name, new_name or next_available_playlist_name(app.store, dated), dry_run)

    def saved(runs: Runs) -> Runs:
        newest = runs.newest(old)
        return replace(runs, made=tuple(replace(r, saved=True) if r is newest else r for r in runs.made))

    if not dry_run:
        daily_runs.change(app.cfg.state_dir, saved)
    return new
