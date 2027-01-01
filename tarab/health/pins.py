"""Pins (local_additions.json) that point to missing files."""

from __future__ import annotations

from ..app import App
from ..core.fsutil import is_gone
from ..core.manifest import load_manifest, unpin_track
from .base import CHECKS, Finding

REPAIR = "The repair forgets this pin. The playlist stays as it is."


class PinsCheck:
    """Every pinned track still exists in Tracks/."""

    name = "pins"
    description = "Pinned songs still exist"

    def run(self, app: App) -> list[Finding]:
        """One finding per stale pin (none while Tracks/ itself is missing: see `playlist-entries`)."""
        if not app.cfg.tracks_dir.is_dir():
            return []
        return [
            Finding(
                self.name,
                "warning",
                f"{playlist} keeps a song whose file is gone: {entry.get('file')}",
                f"{playlist}\0{entry.get('file')}",
                True,
                advice=REPAIR,
            )
            for playlist, entries in load_manifest(app.cfg.state_dir).items()
            for entry in entries
            if entry.get("file") and is_gone(app.cfg.tracks_dir / str(entry["file"]))
        ]

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Unpin stale entries."""
        for finding in findings:
            playlist, filename = finding.subject.split("\0", 1)
            unpin_track(app.cfg.state_dir, playlist, filename)
        return len(findings)


CHECKS.register("pins", PinsCheck())
