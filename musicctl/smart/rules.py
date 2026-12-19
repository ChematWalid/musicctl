"""Smart playlist rules: parsed and validated from `[smart."<name>"]` tables."""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from functools import cached_property
from typing import Any

from ..errors import UsageError
from ..query.expr import Predicate, parse

SORT_KEYS = ("plays", "last_played", "added", "artist", "title", "duration", "year", "random", "none")


@dataclass(frozen=True)
class SmartRule:
    """One smart playlist definition. Every filter is optional; all given filters must match.

    Attributes:
        name: Playlist name (the table key).
        source: Only consider tracks of these playlists (default: every file in Tracks/).
        artist: Artist substrings (any matches), case-insensitive.
        title: Regular expression matched against the title (case-insensitive).
        genre: Genre substrings (any matches), case-insensitive.
        year_min / year_max: Release year bounds (from tags).
        duration_min / duration_max: Length bounds in seconds.
        in_playlist / not_in_playlist: Membership in other playlists.
        played_min / played_max: Play-count bounds within `played_within_days` (all history when 0).
        never_played: Only tracks with no plays in the window.
        added_within_days: Files added to Tracks/ in the last N days.
        where: Filter expression (see `musicctl.query.expr`), combined with the other filters.
        sort / reverse / limit: Ordering and size of the result.
        history: History provider for play counts (default: `[history] source` or cliamp).
    """

    name: str
    source: tuple[str, ...] = ()
    artist: tuple[str, ...] = ()
    title: str = ""
    genre: tuple[str, ...] = ()
    year_min: int = 0
    year_max: int = 0
    duration_min: int = 0
    duration_max: int = 0
    in_playlist: tuple[str, ...] = ()
    not_in_playlist: tuple[str, ...] = ()
    played_min: int = 0
    played_max: int = -1
    played_within_days: int = 0
    never_played: bool = False
    added_within_days: int = 0
    where: str = ""
    sort: str = "none"
    reverse: bool = False
    limit: int = 0
    history: str = ""

    @cached_property
    def filter(self) -> Predicate:
        """The `where` expression as a test for one track."""
        return parse(self.where)

    @property
    def needs_history(self) -> bool:
        """Whether evaluating the rule requires play counts."""
        return (
            self.never_played
            or self.played_min > 0
            or self.played_max >= 0
            or self.sort in ("plays", "last_played")
        )

    @property
    def needs_tags(self) -> bool:
        """Whether evaluating the rule requires audio tags."""
        return bool(
            self.genre
            or self.year_min
            or self.year_max
            or self.duration_min
            or self.duration_max
            or self.sort in ("year", "duration")
        )


_TYPES = {f.name: f.type for f in fields(SmartRule) if f.name != "name"}


def _convert(kind: object, value: Any) -> Any:
    """`value` as the field type `kind`; raises `ValueError` naming what was expected."""
    if kind == "tuple[str, ...]":
        items = [value] if isinstance(value, str) else value
        if isinstance(items, list) and all(isinstance(v, str) for v in items):
            return tuple(items)
        raise ValueError("a string or a list of strings")
    expected, label = {"int": (int, "a whole number"), "bool": (bool, "true or false")}.get(
        str(kind), (str, "a string")
    )
    if type(value) is not expected:
        raise ValueError(label)
    return value


def parse_rule(name: str, table: dict[str, Any]) -> SmartRule:
    """
    Build a rule from its TOML table.

    Raises:
        UsageError: On unknown keys or invalid values (the message names the playlist).
    """
    unknown = set(table) - set(_TYPES)
    if unknown:
        raise UsageError(
            f"Smart playlist '{name}': unknown key(s) {', '.join(sorted(unknown))} (known: {', '.join(sorted(_TYPES))})"
        )
    values: dict[str, Any] = {}
    for key, value in table.items():
        try:
            values[key] = _convert(_TYPES[key], value)
        except ValueError as exc:
            raise UsageError(f"Smart playlist '{name}': {key} must be {exc}, got {value!r}") from exc
    try:
        re.compile(values.get("title", ""))
    except re.error as exc:
        raise UsageError(f"Smart playlist '{name}': invalid title pattern: {exc}") from exc
    rule = SmartRule(name=name, **values)
    try:
        _ = rule.filter
    except UsageError as exc:
        raise UsageError(f"Smart playlist '{name}': {exc}") from exc
    if rule.sort not in SORT_KEYS:
        raise UsageError(f"Smart playlist '{name}': sort must be one of {', '.join(SORT_KEYS)}")
    return rule


def rules_from_config(section: dict[str, Any]) -> list[SmartRule]:
    """Every `[smart."<name>"]` table, in config order."""
    return [parse_rule(name, table) for name, table in section.items() if isinstance(table, dict)]
