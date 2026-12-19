"""
Submitting local plays (cliamp) to scrobble targets (ListenBrainz, Last.fm).

Each target keeps a cursor (`scrobble_state.json`: last submitted play time). Plays after
the cursor are submitted; the cursor only moves when a target accepts them, so failures
are retried on the next run instead of being lost.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..errors import MusicctlError
from .base import HISTORY, Play

log = logging.getLogger("musicctl")

STATE_FILENAME = "scrobble_state.json"
MIN_SECONDS = 30


class ScrobbleTarget(Protocol):
    """A provider that also accepts submissions."""

    name: str

    def configured(self, cfg: MusicConfig) -> bool:
        """Whether credentials/config are present."""
        ...

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        """Submit plays; returns how many were accepted."""
        ...


@dataclass
class ScrobbleResult:
    """Outcome for one target."""

    target: str
    pending: int
    submitted: int
    error: str = ""


def eligible(play: Play) -> bool:
    """Scrobbling rules: needs a title and (when known) at least 30 seconds of track length."""
    return bool(play.title) and (play.duration == 0 or play.duration >= MIN_SECONDS)


def _state_path(cfg: MusicConfig) -> Path:
    return cfg.state_dir / STATE_FILENAME


def load_cursors(cfg: MusicConfig) -> dict[str, datetime]:
    """Target name -> time of the last accepted play."""
    path = _state_path(cfg)
    if not path.is_file():
        return {}
    try:
        return {k: datetime.fromisoformat(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise MusicctlError(
            f"Unreadable {path} ({exc}); fix or delete it (deleting re-sends all history)."
        ) from exc


def save_cursors(cfg: MusicConfig, cursors: dict[str, datetime]) -> None:
    """Persist cursors."""
    atomic_write_text(_state_path(cfg), json.dumps({k: v.isoformat() for k, v in cursors.items()}, indent=2))


def targets(cfg: MusicConfig, names: list[str]) -> list[ScrobbleTarget]:
    """Requested targets, or every configured provider that can submit."""
    chosen = names or [n for n, p in HISTORY.items() if hasattr(p, "submit") and p.configured(cfg)]
    result: list[ScrobbleTarget] = []
    for name in chosen:
        provider = HISTORY.get(name)
        if not hasattr(provider, "submit"):
            raise MusicctlError(f"{name} does not accept scrobbles.")
        result.append(provider)  # type: ignore[arg-type]
    return result


def scrobble(
    cfg: MusicConfig, names: list[str], source: str = "cliamp", dry_run: bool = False
) -> list[ScrobbleResult]:
    """Submit new plays from the local `source` to each target; returns per-target results."""
    cursors = load_cursors(cfg)
    chosen = targets(cfg, names)
    if not chosen:
        raise MusicctlError("No scrobble target configured: set [listenbrainz] user or [lastfm] user.")
    seen = [cursors.get(t.name) for t in chosen]
    oldest = None if None in seen else min(c for c in seen if c is not None)
    all_plays = [p for p in HISTORY.get(source).plays(cfg, since=oldest) if eligible(p)]
    results: list[ScrobbleResult] = []
    for target in chosen:
        cursor = cursors.get(target.name)
        pending = [p for p in all_plays if cursor is None or p.played_at > cursor]
        result = ScrobbleResult(target.name, len(pending), 0)
        if pending and not dry_run:
            try:
                result.submitted = target.submit(cfg, pending)
                cursors[target.name] = pending[-1].played_at
            except MusicctlError as exc:
                result.error = str(exc)
                log.warning("Scrobbling to %s failed (will retry next run): %s", target.name, exc)
        results.append(result)
    if not dry_run:
        save_cursors(cfg, cursors)
    return results
