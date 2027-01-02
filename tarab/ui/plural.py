"""Numbers and lengths of things, for people."""

from __future__ import annotations


def count(number: int, noun: str) -> str:
    """`1 song`, `35 songs`: `noun` is one that only takes an "s"."""
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def some(names: list[str]) -> str:
    """The first three of `names`, and how many more there are."""
    more = len(names) - 3
    return ", ".join(names[:3]) + (f" and {more} more" if more > 0 else "")


def long_time(seconds: int) -> str:
    """`1 h 5 min`, `12 min`, `40 s`."""
    hours, minutes = seconds // 3600, seconds // 60 % 60
    if not hours:
        return f"{minutes} min" if minutes else f"{seconds} s"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"
