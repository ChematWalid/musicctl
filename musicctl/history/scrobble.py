"""
Submitting local plays (cliamp, or those `musicctl watch` recorded) to scrobble targets.

Each target keeps a cursor per source (`scrobble_state.json`: last submitted play). Plays
after the cursor are submitted; the cursor only moves when a target accepts them, so failures
are retried on the next run instead of being lost. When the answer to a batch never came, the
target is asked first which of these plays it has: no play is sent twice. `scrobble.lock` keeps the periodic command
and the watcher from sending the same plays or overwriting each other's cursors.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import Protocol

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..errors import MusicctlError
from ..platform.reading import read_json_if_there
from ..sinks.http import UnknownOutcomeError
from . import mpris, phone
from .base import HISTORY, OwnScrobbles, Play

log = logging.getLogger("musicctl")

STATE_FILENAME = "scrobble_state.json"
LOCK_FILENAME = "scrobble.lock"
MIN_SECONDS = 30
BATCH = 50
UNANSWERED = "unanswered:"
"""Before the key of a cursor: up to where plays were sent without an answer."""


class ScrobbleTarget(Protocol):
    """A provider that also accepts submissions."""

    name: str

    def configured(self, cfg: MusicConfig) -> bool:
        """Whether credentials/config are present."""
        ...

    def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
        """Submit plays; returns how many were accepted."""
        ...

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """What it has."""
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
    try:
        return {k: datetime.fromisoformat(v) for k, v in read_json_if_there(path, {}).items()}
    except (ValueError, TypeError, AttributeError) as exc:
        raise MusicctlError(
            f"musicctl cannot read which plays it has sent already: {path} is damaged ({exc}). Nothing is sent, "
            "as without this file all of them are sent again. A backup can have a good one."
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


def announce(cfg: MusicConfig, names: list[str], play: Play) -> None:
    """Show `play` as the current track on every target that supports it."""
    for target in targets(cfg, names):
        if not hasattr(target, "now_playing"):
            continue
        try:
            target.now_playing(cfg, play)
        except MusicctlError as exc:
            log.info("Now playing was not sent to %s: %s", target.name, exc)


def _cursor_key(source: str, target: str) -> str:
    """The other sources have always shared one cursor; a new key would send their history again."""
    return f"{source}:{target}" if source in (mpris.NAME, phone.NAME) else target


def _batches(
    cfg: MusicConfig, target: ScrobbleTarget, pending: list[Play], unanswered: datetime | None
) -> list[tuple[list[Play], datetime]]:
    """
    What is to be sent, with the cursor after it. Of the `unanswered` batch only what the target does not have.

    The second tells which play it is: a target may correct the names.
    """
    sent = [play for play in pending if unanswered and play.cursor <= unanswered]
    batches = [(list(batch), batch[-1].cursor) for batch in batched(pending[len(sent) :], BATCH)]
    if not sent or not unanswered:
        return batches
    since = min(play.played_at for play in sent) - timedelta(seconds=2)
    there = {int(play.played_at.timestamp()) for play in target.plays(cfg, since)}
    missing = [play for play in sent if int(play.played_at.timestamp()) not in there]
    return [(missing, unanswered), *batches]


def _submit(
    cfg: MusicConfig, target: ScrobbleTarget, key: str, pending: list[Play], cursors: dict[str, datetime]
) -> Iterator[int]:
    """How many plays of each batch were accepted. A batch is noted as unanswered until its answer is there."""
    open_key = UNANSWERED + key
    for batch, cursor in _batches(cfg, target, pending, cursors.get(open_key)):
        cursors[open_key] = cursor
        save_cursors(cfg, cursors)
        try:
            accepted = target.submit(cfg, batch) if batch else 0
        except UnknownOutcomeError:
            raise
        except MusicctlError:
            del cursors[open_key]
            save_cursors(cfg, cursors)
            raise
        del cursors[open_key]
        cursors[key] = cursor
        save_cursors(cfg, cursors)
        yield accepted


def scrobble(
    cfg: MusicConfig, names: list[str], source: str = "cliamp", dry_run: bool = False
) -> list[ScrobbleResult]:
    """
    Submit new plays from the local `source` to each target; returns per-target results.

    Raises:
        LibraryBusyError: If another process is still submitting after 60 seconds.
    """
    if dry_run:
        return _scrobble(cfg, names, source, dry_run)
    with library_lock(cfg.state_dir, timeout=60, filename=LOCK_FILENAME):
        return _scrobble(cfg, names, source, dry_run)


def _new_plays(cfg: MusicConfig, source: str, since: datetime | None) -> list[Play]:
    provider = HISTORY.get(source)
    if isinstance(provider, OwnScrobbles):
        return provider.to_scrobble(cfg, since)
    return provider.plays(cfg, since=since)


def _scrobble(cfg: MusicConfig, names: list[str], source: str, dry_run: bool) -> list[ScrobbleResult]:
    """The cursor is saved after each batch, so that a later failure does not send it again."""
    cursors = load_cursors(cfg)
    chosen = targets(cfg, names)
    if not chosen:
        raise MusicctlError(
            "No scrobble target configured: set [listenbrainz] user or [lastfm] user.", action="edit_settings"
        )
    seen = [cursors.get(_cursor_key(source, t.name)) for t in chosen]
    oldest = None if None in seen else min(c for c in seen if c is not None)
    all_plays = [p for p in _new_plays(cfg, source, oldest) if eligible(p)]
    results: list[ScrobbleResult] = []
    for target in chosen:
        key = _cursor_key(source, target.name)
        cursor = cursors.get(key)
        pending = sorted(
            (p for p in all_plays if cursor is None or p.cursor > cursor), key=lambda p: p.cursor
        )
        result = ScrobbleResult(target.name, len(pending), 0)
        if pending and not dry_run:
            try:
                for accepted in _submit(cfg, target, key, pending, cursors):
                    result.submitted += accepted
            except MusicctlError as exc:
                result.error = str(exc)
                log.warning(
                    "Scrobbling to %s failed (will retry next run): %s",
                    target.name,
                    exc,
                    extra={"action": exc.action},
                )
        results.append(result)
    return results
