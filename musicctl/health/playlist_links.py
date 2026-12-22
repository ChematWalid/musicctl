"""Playlist folders whose links do not match their `.m3u8`."""

from __future__ import annotations

from ..app import App
from ..core.fsutil import LINK_MODES
from ..core.naming import AUDIO_EXTENSIONS
from ..ui.plural import count
from .base import CHECKS, Finding


class PlaylistLinksCheck:
    """Each playlist folder links exactly the playlist's tracks."""

    name = "playlist-links"
    description = "Playlist folders match their playlists (hardlinks/symlinks)"

    def run(self, app: App) -> list[Finding]:
        """Missing, stray or broken links per playlist."""
        if app.cfg.link_mode not in LINK_MODES:
            return []
        findings = []
        for name in app.store.names():
            entries = app.store.load(name)
            expected = {
                app.store.link_name(e.filename, i, len(entries))
                for i, e in enumerate(entries, start=1)
                if (app.cfg.tracks_dir / e.filename).is_file()
            }
            folder = app.store.folder(name)
            present = (
                {p.name for p in folder.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS}
                if folder.is_dir()
                else set()
            )
            broken = (
                {p.name for p in folder.iterdir() if p.is_symlink() and not p.exists()}
                if folder.is_dir()
                else set()
            )
            missing, stray = expected - present, present - expected
            if missing or stray or broken:
                findings.append(
                    Finding(
                        self.name,
                        "warning",
                        f"{name}: {len(missing)} missing, {len(stray)} stray, {count(len(broken), 'broken link')}",
                        name,
                        True,
                    )
                )
        return findings

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Re-save each playlist, which recreates and prunes links."""
        for finding in findings:
            app.store.save(finding.subject, app.store.load(finding.subject))
        return len(findings)


CHECKS.register("playlist-links", PlaylistLinksCheck())
