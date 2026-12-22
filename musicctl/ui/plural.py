"""Numbers of things, for people."""

from __future__ import annotations


def count(number: int, noun: str) -> str:
    """`1 song`, `35 songs`: `noun` is one that only takes an "s"."""
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
