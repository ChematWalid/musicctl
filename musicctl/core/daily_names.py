"""What the recommendation playlists of each day are called."""

from __future__ import annotations

from datetime import date

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
"""Always English, whatever the language of the system: they are names of files."""


def _name(weekday: str) -> str:
    return f"{weekday} Recommendation"


NAMES = {_name(weekday): weekday for weekday in WEEKDAYS}
"""The weekday of each of these playlists."""


def daily_name(day: date) -> str:
    """`Monday Recommendation` for a Monday."""
    return _name(WEEKDAYS[day.weekday()])


def is_daily(playlist: str) -> bool:
    """Whether `playlist` is the one of a weekday. If the user renamed it, it is theirs."""
    return playlist in NAMES
