"""What a file may be called: anything without `/` and NUL, in any case."""

from __future__ import annotations


def allowed(name: str) -> bool:
    """Whether `name`, one part of a path without control characters, can be the name of a file."""
    return True


def usable(name: str) -> str:
    """`name`, or one like it if no file can be called that."""
    return name


def same_file(name: str) -> str:
    """What two names have in common when they mean the same file in a folder."""
    return name
