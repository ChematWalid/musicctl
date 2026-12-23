"""Plays recorded by `musicctl watch` from MPRIS players: one JSON object per line in `plays.jsonl`."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from ..core.config import MusicConfig
from .base import HISTORY, Play

log = logging.getLogger("musicctl")

NAME = "mpris"
FILENAME = "plays.jsonl"
KEPT_PLAYS = 1 << 15
"""Lines that `musicctl serve` need not parse again: the journal only grows at its end."""


def journal_path(cfg: MusicConfig) -> Path:
    """Where the plays are stored."""
    return cfg.state_dir / FILENAME


@lru_cache(maxsize=KEPT_PLAYS)
def _play(line: str) -> Play:
    row = json.loads(line)
    row |= {k: datetime.fromisoformat(row[k]) for k in ("played_at", "logged_at")}
    return Play(**row)


class MprisHistory:
    """Local history recorded by `musicctl watch`."""

    name = NAME
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True once something was recorded."""
        return journal_path(cfg).is_file()

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Plays recorded after `since`, oldest first."""
        path = journal_path(cfg)
        if not path.is_file():
            return []
        plays = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line:
                continue
            try:
                play = _play(line)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                log.warning("Skipping an unreadable line in %s: %s", path, exc)
                continue
            if since is None or play.cursor > since:
                plays.append(play)
        return sorted(plays, key=lambda p: p.played_at)

    def record(self, cfg: MusicConfig, play: Play) -> None:
        """Append `play`, after every earlier one even if the clock was set back."""
        now = datetime.now(UTC)
        latest = max((p.cursor for p in self.plays(cfg)), default=now - timedelta(1))
        row = asdict(replace(play, logged_at=max(now, latest + timedelta(microseconds=1))))
        path = journal_path(cfg)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            # The newline comes first so that a line cut short by a crash cannot swallow this one.
            f.write("\n" + json.dumps(row, ensure_ascii=False, default=datetime.isoformat))


MPRIS = MprisHistory()
HISTORY.register(NAME, MPRIS)
