"""Plays recorded by `musicctl watch` from the players on the bus: `plays.jsonl` and `plays-details.jsonl`."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..core.config import MusicConfig
from . import journal
from .base import HISTORY, Play

NAME = "mpris"
JOURNAL_FIELDS = ("played_at", "artist", "title", "path", "duration", "player", "logged_at")
"""All that an older musicctl accepts in a line, and each of them has to be there."""


def journal_path(cfg: MusicConfig) -> Path:
    """Where the plays are stored."""
    return cfg.state_dir / journal.COUNTED


def _key(play: Play) -> tuple[datetime, str, str, str]:
    return play.played_at, play.player, play.artist, play.title


class MprisHistory:
    """Local history recorded by `musicctl watch`."""

    name = NAME
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True once something was recorded."""
        return journal_path(cfg).is_file()

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Plays recorded after `since`, oldest first."""
        plays = [p for p in journal.read(journal_path(cfg)) if since is None or p.cursor > since]
        details: dict[tuple[datetime, str, str, str], Play] = {}
        for line in journal.read(cfg.state_dir / journal.DETAILS) if plays else []:
            if before := details.get(_key(line)):
                heard = before.heard if line.heard is None else line.heard
                line = replace(line, heard=heard, source=line.source or before.source)
            details[_key(line)] = line
        for i, play in enumerate(plays):
            if known := details.get(_key(play)):
                plays[i] = replace(play, heard=known.heard, source=known.source)
        return sorted(plays, key=lambda p: p.played_at)

    def record(self, cfg: MusicConfig, play: Play) -> None:
        """Append `play`, after every earlier one even if the clock was set back."""
        now = datetime.now(UTC)
        path = journal_path(cfg)
        latest = max((p.cursor for p in journal.read(path)), default=now - timedelta(1))
        logged = replace(play, logged_at=max(now, latest + timedelta(microseconds=1)))
        journal.append(path, [{name: getattr(logged, name) for name in JOURNAL_FIELDS}])
        if play.source:
            self.note(cfg, play)

    def note(self, cfg: MusicConfig, play: Play) -> None:
        """Keep what is known by now about `heard` and `source` of a recorded play; the last word counts."""
        names = ("played_at", "player", "artist", "title", "heard", "source")
        journal.append(cfg.state_dir / journal.DETAILS, [{name: getattr(play, name) for name in names}])


MPRIS = MprisHistory()
HISTORY.register(NAME, MPRIS)
