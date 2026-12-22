"""Playlist entries that point to files missing from Tracks/."""

from __future__ import annotations

from ..app import App
from ..ui.plural import count
from .base import CHECKS, Finding


class PlaylistEntriesCheck:
    """Every `.m3u8` entry references an existing audio file."""

    name = "playlist-entries"
    description = "Playlist entries point to existing files"

    def run(self, app: App) -> list[Finding]:
        """One finding per playlist with missing files."""
        if not app.cfg.tracks_dir.is_dir():
            return [
                Finding(self.name, "error", f"Tracks folder is missing: {app.cfg.tracks_dir} (not mounted?)")
            ]
        findings = []
        for name in app.store.names():
            missing = [
                e.filename for e in app.store.load(name) if not (app.cfg.tracks_dir / e.filename).is_file()
            ]
            if missing:
                preview = ", ".join(missing[:3]) + ("..." if len(missing) > 3 else "")
                findings.append(
                    Finding(
                        self.name,
                        "error",
                        f"{name}: {count(len(missing), 'missing file')}: {preview}",
                        name,
                        True,
                    )
                )
        return findings

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Drop entries whose file is gone (the change can be reverted with `musicctl undo`)."""
        fixed = 0
        for finding in findings:
            entries = app.store.load(finding.subject)
            kept = [e for e in entries if (app.cfg.tracks_dir / e.filename).is_file()]
            app.store.save(finding.subject, kept)
            fixed += len(entries) - len(kept)
        return fixed


CHECKS.register("playlist-entries", PlaylistEntriesCheck())
