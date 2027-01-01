"""Playlist entries that point to files missing from Tracks/."""

from __future__ import annotations

from ..app import App
from ..core.fsutil import is_gone
from ..ops.library import folders
from ..ui.plural import some
from .base import CHECKS, Finding

REPAIR = "The repair takes these songs off the playlist, which can be undone."


class PlaylistEntriesCheck:
    """Every `.m3u8` entry references an existing audio file."""

    name = "playlist-entries"
    description = "Playlist entries point to existing files"

    def run(self, app: App) -> list[Finding]:
        """One finding per playlist with missing files."""
        if not app.cfg.tracks_dir.is_dir():
            songs, _playlists = folders.look(app.cfg)
            if not songs.problem:
                return []
            return [Finding(self.name, "error", songs.problem, action="connect_disk")]
        findings = []
        for name in app.store.names():
            missing = [e.filename for e in app.store.load(name) if is_gone(app.cfg.tracks_dir / e.filename)]
            if missing:
                gone = (
                    "1 song whose file is" if len(missing) == 1 else f"{len(missing)} songs whose files are"
                )
                findings.append(
                    Finding(
                        self.name,
                        "error",
                        f"{name} has {gone} gone: {some(missing)}",
                        name,
                        True,
                        advice=REPAIR,
                    )
                )
        return findings

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Drop entries whose file is gone (the change can be reverted with `tarab undo`)."""
        fixed = 0
        for finding in findings:
            entries = app.store.load(finding.subject)
            kept = [e for e in entries if not is_gone(app.cfg.tracks_dir / e.filename)]
            app.store.save(finding.subject, kept)
            fixed += len(entries) - len(kept)
        return fixed


CHECKS.register("playlist-entries", PlaylistEntriesCheck())
