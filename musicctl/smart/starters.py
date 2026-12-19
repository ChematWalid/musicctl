"""Ready-made rules to begin with. Add one with `STARTERS.register(name, Starter(about, table))`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..registry import Registry


@dataclass(frozen=True)
class Starter:
    """A rule somebody may want.

    Attributes:
        about: What the playlist holds, in one sentence.
        rule: Its settings, as in a `[smart."Name"]` table.
    """

    about: str
    rule: dict[str, Any] = field(default_factory=dict)


STARTERS: Registry[Starter] = Registry("starter rule", "musicctl.smart_starters")

STARTERS.register(
    "Most Played",
    Starter("The 50 songs you played most in the last 90 days.",
            {"played_min": 1, "played_within_days": 90, "sort": "plays", "limit": 50}),
)  # fmt: skip
STARTERS.register(
    "Recently Added",
    Starter("Songs added in the last 30 days, newest first.", {"added_within_days": 30, "sort": "added"}),
)
STARTERS.register(
    "Forgotten",
    Starter("Songs you played at least 3 times, but not in the last 180 days.",
            {"where": "plays>=3 last_played>=180", "sort": "plays", "limit": 50}),
)  # fmt: skip
STARTERS.register(
    "Never Played",
    Starter("Songs you have not listened to yet, newest first.", {"never_played": True, "sort": "added"}),
)
