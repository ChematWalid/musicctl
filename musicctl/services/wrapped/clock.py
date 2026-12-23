"""When music is played."""

from __future__ import annotations

from calendar import day_name
from collections import Counter

from .base import FEW_PLAYS, Chapter, Review

HABITS = (
    ("an early bird", range(5, 9)),
    ("a daytime listener", range(9, 17)),
    ("an evening listener", range(17, 22)),
    ("a night owl", (22, 23, 0, 1, 2, 3, 4)),
)
"""What people are called who play most music, per hour, in these hours."""


def chapter(review: Review) -> Chapter | None:
    """Plays by hour and by weekday, in local time."""
    if len(review.listens) < FEW_PLAYS:
        return None
    by_hour = Counter(x.at.hour for x in review.listens)
    by_weekday = Counter(x.day.weekday() for x in review.listens)
    habit, _ = max(HABITS, key=lambda it: sum(by_hour[hour] for hour in it[1]) / len(it[1]))
    hours, weekdays = [by_hour[h] for h in range(24)], [by_weekday[d] for d in range(7)]
    hour, weekday = hours.index(max(hours)), weekdays.index(max(weekdays))
    return Chapter(
        "Your listening clock",
        f"You are {habit}. Most songs begin after {hour}:00, and on {day_name[weekday]}s.",
        {"hours": hours, "weekdays": weekdays, "hour": hour, "weekday": weekday, "habit": habit},
    )
