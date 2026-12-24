"""
Plays that a music app on the phone told the server for it: `plays-phone.jsonl`.

An app tells a play once it was heard long enough, sometimes twice, and days later when there was no connection.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from ..core.config import MusicConfig
from . import journal
from .base import HISTORY, Play

NAME = "phone"
SHORTEST = timedelta(seconds=30)
"""Two plays of one song that begin within this time are one, also when its length is not known."""


def _same_listen(play: Play) -> Callable[[Play], bool]:
    """
    Whether another play is the same listen.

    An app tells a play after half of the song at the earliest, so nobody hears one twice in less.
    """
    apart = max(SHORTEST, timedelta(seconds=play.duration / 2))
    return lambda other: other.path == play.path and abs(other.played_at - play.played_at) < apart


class PhoneHistory:
    """What was heard on the phone."""

    name = NAME
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True once something was heard there."""
        return (cfg.state_dir / journal.PHONE).is_file()

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Plays that were told after `since`, the one that began first in front."""
        plays = journal.read(cfg.state_dir / journal.PHONE)
        return sorted((p for p in plays if since is None or p.cursor > since), key=lambda p: p.played_at)

    def record(self, cfg: MusicConfig, play: Play) -> bool:
        """Keep `play`, unless it is known. Returns whether it is new."""
        told = replace(play, player=NAME, logged_at=datetime.now(UTC))
        return journal.add_new(cfg.state_dir / journal.PHONE, told, _same_listen(told))


PHONE = PhoneHistory()
HISTORY.register(NAME, PHONE)
