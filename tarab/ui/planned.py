"""What a dry run found, in the same words for people and for `--json`."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Planned:
    """
    One kind of change that a command would make.

    Attributes:
        what: In words that follow "would", e.g. `download 12 songs`.
        items: What it is about, by name.
        deletes: Something would be gone afterwards, here or on a service.
    """

    what: str
    items: list[str] = field(default_factory=list)
    deletes: bool = False


def planned(what: str, items: Iterable[str], deletes: bool = False) -> list[Planned]:
    """One change, or none when it is about nothing."""
    names = list(items)
    return [Planned(what, names, deletes)] if names else []


def describe(changes: Iterable[Planned]) -> str:
    """The changes for people, each with its items below."""
    lines = [
        line
        for change in changes
        for line in (f"Would {change.what}", *(f"    {name}" for name in change.items))
    ]
    return "\n".join(lines) or "Nothing would change."
