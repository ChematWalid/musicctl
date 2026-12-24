"""
The plays of cliamp (`cliamp history --json`), and the copy of them that stays.

cliamp notes a song when it starts, lists each file once, with the last time, and drops all but 200 of them.
So every reader copies what is new to `plays-cliamp.jsonl`.
"""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import replace
from datetime import datetime

from ..core.config import MusicConfig
from ..errors import MusicctlError, UnreadableError
from ..platform.programs import find_program
from . import journal
from .base import HISTORY, Play

log = logging.getLogger("musicctl")

NAME = "cliamp"
ANSWER_SECONDS = 30


def parse_time(raw: str) -> datetime:
    """ISO-8601 timestamp (with `Z`) to an aware datetime."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


class CliampHistory:
    """Local history recorded by cliamp."""

    name = NAME
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True when cliamp is installed, or was."""
        return find_program("cliamp") is not None or (cfg.state_dir / journal.CLIAMP).is_file()

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """All plays after `since`, also those that cliamp has dropped, oldest first."""
        return _after(since, self._keep(cfg, self._listed()))

    def to_scrobble(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Only what cliamp lists now: a service that is new must not get the plays of years."""
        listed = self._listed()
        self._keep(cfg, listed)
        return _after(since, listed)

    def keep(self, cfg: MusicConfig) -> None:
        """Copy the new plays of cliamp before it drops them."""
        self._keep(cfg, self._listed())

    def _keep(self, cfg: MusicConfig, listed: list[Play]) -> list[Play]:
        """Every play there is, once the new ones among `listed` are copied."""
        path = cfg.state_dir / journal.CLIAMP
        known = journal.read(path)
        new = journal.missing(known, listed)
        if new:
            try:
                journal.add(path, listed)
            except (OSError, UnreadableError) as exc:
                log.warning("The plays of cliamp could not be copied to %s: %s", path, exc)
        return known + new

    def _listed(self) -> list[Play]:
        try:
            return self.listed()
        except MusicctlError as exc:
            log.warning("%s", exc)
            return []

    def listed(self) -> list[Play]:
        """What cliamp itself still has. Raises `MusicctlError` when it does not tell."""
        cliamp_bin = find_program("cliamp")
        if not cliamp_bin:
            return []
        try:
            proc = subprocess.run(
                [cliamp_bin, "history", "--limit", "0", "--json"],
                capture_output=True,
                encoding="utf-8",
                check=False,
                timeout=ANSWER_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise MusicctlError(f"cliamp history failed: {exc}") from exc
        if proc.returncode != 0:
            raise MusicctlError(f"cliamp history failed: {proc.stderr.strip()}")
        try:
            raw = json.loads(proc.stdout.strip() or "[]")
        except json.JSONDecodeError as exc:
            raise MusicctlError(f"cliamp history returned invalid JSON: {exc}") from exc
        entries = [e for e in raw or [] if isinstance(e, dict) and e.get("played_at")]
        return [play for entry in entries if (play := _to_play(entry))]


def _after(since: datetime | None, plays: list[Play]) -> list[Play]:
    return sorted((p for p in plays if since is None or p.played_at > since), key=lambda p: p.played_at)


def _to_play(entry: dict[str, object]) -> Play | None:
    """The play of one entry; None when cliamp does not know its time, for which it writes the year 1."""
    try:
        played_at = parse_time(str(entry["played_at"]))
        duration = int(str(entry.get("duration_secs") or 0))
    except ValueError as exc:
        log.warning("Skipping a play of cliamp: %s", exc)
        return None
    if played_at.year == 1:
        return None
    label = str(entry.get("title") or "").strip()
    artist = str(entry.get("artist") or "").strip()
    path = str(entry.get("path") or "")
    if not label and path:
        label = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if artist and not label.startswith(f"{artist} - "):
        play = Play(played_at, artist, label, path, duration, NAME)
    else:
        play = Play.from_label(label, played_at, path, duration, NAME)
    return replace(play, album=str(entry.get("album") or ""))


CLIAMP = CliampHistory()
HISTORY.register(NAME, CLIAMP)
