"""Smart playlist rules: parsed and validated from `[smart."<name>"]` tables."""

from __future__ import annotations

import logging
import re
import tomllib
from dataclasses import dataclass, fields
from functools import cached_property
from typing import Any

from ..core.config import MusicConfig
from ..core.naming import sanitize_filename
from ..core.toml import set_key
from ..errors import UsageError
from ..language.expr import Predicate, parse
from .sorting import NEEDS_PLAYS, SORTERS

log = logging.getLogger("musicctl")

MAX_DAYS = 700_000
"""More would be before the year 1, which no date can hold."""
SORT_KEYS = (*SORTERS, "random", "none")


@dataclass(frozen=True)
class SmartRule:
    """One smart playlist definition. Every filter is optional; all given filters must match.

    Attributes:
        name: Playlist name (the table key).
        source: Only consider tracks of these playlists (default: every file in Tracks/).
        artist: Artist substrings (any matches), case-insensitive.
        title: Regular expression matched against the title in the tags and in the file name (case-insensitive).
        genre: Genre substrings (any matches), case-insensitive.
        year_min / year_max: Release year bounds (from tags).
        duration_min / duration_max: Length bounds in seconds.
        in_playlist / not_in_playlist: Membership in other playlists.
        played_min / played_max: Play-count bounds within `played_within_days` (all history when 0).
        never_played: Only tracks with no plays in the window.
        added_within_days: Files added to Tracks/ in the last N days.
        where: Filter expression (see `musicctl.language.expr`), combined with the other filters.
        sort / reverse / limit: Ordering and size of the result.
        history: History provider for play counts (default: `[history] source`, else all).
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
    def playlists(self) -> tuple[str, ...]:
        """The playlists that the rule names, each once."""
        return tuple(dict.fromkeys((*self.source, *self.in_playlist, *self.not_in_playlist)))

    @property
    def needs_history(self) -> bool:
        """Whether evaluating the rule requires play counts."""
        return self.never_played or self.played_min > 0 or self.played_max >= 0 or self.sort in NEEDS_PLAYS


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
            f"Smart playlist '{name}': unknown key: {', '.join(sorted(unknown))} (known: {', '.join(sorted(_TYPES))})"
        )
    values: dict[str, Any] = {}
    for key, value in table.items():
        try:
            values[key] = _convert(_TYPES[key], value)
        except ValueError as exc:
            raise UsageError(f"Smart playlist '{name}': {key} must be {exc}, got {value!r}") from exc
    for key in ("played_within_days", "added_within_days"):
        if values.get(key, 0) > MAX_DAYS:
            raise UsageError(f"Smart playlist '{name}': {key} is too large (at most {MAX_DAYS})")
    try:
        re.compile(values.get("title", ""))
    except (re.error, OverflowError, RecursionError) as exc:
        raise UsageError(f"Smart playlist '{name}': invalid title pattern: {exc}") from exc
    rule = SmartRule(name=name, **values)
    try:
        _ = rule.filter
    except UsageError as exc:
        raise UsageError(f"Smart playlist '{name}': {exc}") from exc
    if rule.sort not in SORT_KEYS:
        raise UsageError(f"Smart playlist '{name}': sort must be one of {', '.join(SORT_KEYS)}")
    return rule


def rule_table(rule: SmartRule) -> dict[str, Any]:
    """The TOML table of `rule`: what differs from the defaults."""
    values = {f.name: (getattr(rule, f.name), f.default) for f in fields(SmartRule) if f.name != "name"}
    return {k: list(v) if isinstance(v, tuple) else v for k, (v, default) in values.items() if v != default}


def same_name(name: str) -> str:
    """Comparable form of a rule name: two that are written to the same playlist are the same rule."""
    return sanitize_filename(name).casefold()


def filled_by_rules(cfg: MusicConfig) -> dict[str, str]:
    """Playlists that rules fill: the casefolded name of each -> the name of its rule."""
    return {same_name(rule): rule for rule in cfg.section("smart")}


def stored_name(document: dict[str, Any], name: str) -> str | None:
    """Key of the rule `name` in a parsed config (None when it has none)."""
    section = document.get("smart", {})
    keys = [k for k, table in section.items() if isinstance(table, dict)] if isinstance(section, dict) else []
    return next((k for k in keys if same_name(k) == same_name(name)), None)


def put_rule(text: str, rule: SmartRule) -> str:
    """
    The config `text` with `rule` in place of the one of that name, or added; comments stay.

    New settings come first, so that the rule is never empty. The type is compared too, since true equals 1. A
    rule that is written in a way that cannot be changed key by key is written anew.
    """
    key, table = ("smart", rule.name), rule_table(rule)
    old = tomllib.loads(text).get("smart", {}).get(rule.name)
    if old is None:
        return set_key(text, key, table)
    try:
        new = text
        for name in sorted({**old, **table}, key=lambda n: n not in table):
            value = table.get(name)
            if old.get(name) != value or type(old.get(name)) is not type(value):
                new = set_key(new, (*key, name), value)
        return new
    except ValueError:
        return set_key(set_key(text, key, None), key, table)


def rules_from_config(section: dict[str, Any]) -> list[SmartRule]:
    """Every `[smart."<name>"]` table, in config order."""
    return [parse_rule(name, table) for name, table in section.items() if isinstance(table, dict)]


def configured_rules(cfg: MusicConfig) -> list[SmartRule]:
    """Rules from `[smart."<name>"]` tables. One that cannot be understood is left out, with a warning."""
    rules = []
    for name, table in cfg.section("smart").items():
        try:
            rules += rules_from_config({name: table})
        except UsageError as exc:
            log.warning("%s. This rule is left out.", exc)
    return rules
