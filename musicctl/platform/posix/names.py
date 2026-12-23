"""What a file may be called."""

from __future__ import annotations


def allowed(name: str) -> bool:
    """Whether `name`, one part of a path without control characters, can be the name of a file."""
    return bool(name)
