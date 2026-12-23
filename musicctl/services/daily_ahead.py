"""When the songs of a daily playlist go, if one is made on each chosen day from now on."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

from ..core.daily_names import WEEKDAYS, daily_name
from .daily import DailySettings
from .daily_cleanup import DELETE
from .daily_runs import Made, Runs


def songs_go_on(names: Sequence[str], runs: Runs, chosen: DailySettings, first: date) -> dict[str, date]:
    """
    The days on which the songs of the playlists `names` go, for those whose songs can go at all.

    Args:
        names: The daily playlists that are there, newest first.
        first: The first day on which another one can be made.
    """
    leaving = _playlists_go_on(names, chosen, first)
    return {name: day for name, day in leaving.items() if _can_go(runs.newest(name), chosen)}


def _can_go(run: Made | None, chosen: DailySettings) -> bool:
    if run is None or run.saved or not run.files:
        return False
    return DELETE == run.after == chosen.daily_after


def _playlists_go_on(names: Sequence[str], chosen: DailySettings, first: date) -> dict[str, date]:
    """Each weekday comes once: after that, every new one only replaces its own."""
    there, leaving = list(names), dict[str, date]()
    for days in range(len(WEEKDAYS) + 1):
        made_on = first + timedelta(days=days)
        if WEEKDAYS[made_on.weekday()] not in chosen.daily_days:
            continue
        new = daily_name(made_on)
        stay = [name for name in there if name != new][: chosen.daily_keep - 1]
        for name in set(there).difference(stay).intersection(names):
            leaving.setdefault(name, made_on)
        there = [new, *stay]
    return leaving
