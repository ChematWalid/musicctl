"""Parsing of user-supplied playlist positions and ranges."""

from __future__ import annotations

import argparse

_START_WORDS = frozenset({"start", "top", "first", "begin", "beginning", "0"})
_END_WORDS = frozenset({"end", "bottom", "last", ""})


def resolve_insert_index(position: str | int, length: int) -> int:
    """
    Convert `start`/`end`, a 1-based index, or a negative index into a 0-based list index.

    Raises:
        ValueError: If `position` is not a recognised word or integer.
    """
    if isinstance(position, int):
        if position <= 1:
            return 0
        return min(position - 1, length)

    pos = str(position).strip().lower()
    if pos in _START_WORDS:
        return 0
    if pos in _END_WORDS:
        return length
    try:
        idx = int(pos)
    except ValueError as exc:
        raise ValueError(f"Invalid position '{position}'. Use 'start', 'end', or a 1-based index.") from exc
    if idx < 0:
        return max(0, length + idx + 1)
    if idx <= 1:
        return 0
    return min(idx - 1, length)


def parse_range(range_spec: str, length: int) -> tuple[int, int]:
    """Parse a 1-based inclusive `START:END` spec into clamped 0-based slice bounds."""
    parts = range_spec.split(":", 1)
    if len(parts) != 2:
        raise ValueError(f"Invalid range '{range_spec}'. Expected START:END (1-based, e.g. 1:50).")
    start = int(parts[0]) - 1 if parts[0].strip() else 0
    end = int(parts[1]) if parts[1].strip() else length
    return max(0, start), min(length, end)


def at_least_one(text: str) -> int:
    """An argument type: how many. Raises `ArgumentTypeError` for a number below 1."""
    try:
        number = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r} is no whole number") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def position(text: str) -> str:
    """An argument type: `text` if it is a position. Raises `ArgumentTypeError`, before anything is done."""
    try:
        resolve_insert_index(text, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return text
