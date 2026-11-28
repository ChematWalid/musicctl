"""cliamp's own play history (`cliamp history --json`)."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from datetime import datetime

from ..core.config import MusicConfig
from .base import HISTORY, Play

log = logging.getLogger("musicctl")


def parse_time(raw: str) -> datetime:
    """ISO-8601 timestamp (with `Z`) to an aware datetime."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


class CliampHistory:
    """Local history recorded by cliamp."""

    name = "cliamp"
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True when cliamp is installed."""
        return shutil.which("cliamp") is not None

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """All recorded plays after `since`, oldest first."""
        cliamp_bin = shutil.which("cliamp")
        if not cliamp_bin:
            return []
        proc = subprocess.run(
            [cliamp_bin, "history", "--limit", "0", "--json"], capture_output=True, text=True, check=False
        )
        if proc.returncode != 0:
            log.warning("cliamp history failed: %s", proc.stderr.strip())
            return []
        if not proc.stdout.strip():
            return []
        try:
            raw = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            log.warning("cliamp history returned invalid JSON: %s", exc)
            return []
        plays = [self._to_play(e) for e in raw if isinstance(e, dict) and e.get("played_at")]
        plays = [p for p in plays if since is None or p.played_at > since]
        return sorted(plays, key=lambda p: p.played_at)

    def _to_play(self, entry: dict[str, object]) -> Play:
        label = str(entry.get("title") or "").strip()
        path = str(entry.get("path") or "")
        if not label and path:
            label = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return Play.from_label(
            label,
            parse_time(str(entry["played_at"])),
            path,
            int(str(entry.get("duration_secs") or 0)),
            "cliamp",
        )


HISTORY.register("cliamp", CliampHistory())
