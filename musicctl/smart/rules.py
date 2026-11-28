"""Smart playlist rules: parsed and validated from `[smart."<name>"]` tables."""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any

from ..errors import UsageError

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
    sort: str = "none"
    reverse: bool = False
    limit: int = 0
    history: str = ""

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
        return bool(self.genre or self.year_min or self.year_max or self.sort == "year")


_TUPLE_FIELDS = {f.name for f in fields(SmartRule) if f.type == "tuple[str, ...]"}
_KNOWN = {f.name for f in fields(SmartRule)} - {"name"}


def parse_rule(name: str, table: dict[str, Any]) -> SmartRule:
    """
    Build a rule from its TOML table.

    Raises:
        UsageError: On unknown keys or invalid values (the message names the playlist).
    """
    unknown = set(table) - _KNOWN
    if unknown:
        raise UsageError(
            f"Smart playlist '{name}': unknown key(s) {', '.join(sorted(unknown))} (known: {', '.join(sorted(_KNOWN))})"
        )
    values: dict[str, Any] = {}
    for key, value in table.items():
        if key in _TUPLE_FIELDS:
            values[key] = (str(value),) if isinstance(value, str) else tuple(str(v) for v in value)
        else:
            values[key] = value
    rule = SmartRule(name=name, **values)
    if rule.sort not in SORT_KEYS:
        raise UsageError(f"Smart playlist '{name}': sort must be one of {', '.join(SORT_KEYS)}")
    return rule


def rules_from_config(section: dict[str, Any]) -> list[SmartRule]:
    """Every `[smart."<name>"]` table, in config order."""
    return [parse_rule(name, table) for name, table in section.items() if isinstance(table, dict)]
