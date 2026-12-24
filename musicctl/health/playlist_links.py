"""Playlist folders whose links do not match their `.m3u8`."""

from __future__ import annotations

from pathlib import Path

from ..app import App
from ..core.fsutil import LINK_MODES
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..platform.links import can_link
from ..platform.names import same_file
from ..ui.plural import count
from .base import CHECKS, Finding


def _expected(app: App, entries: list[PlaylistEntry], folder: Path) -> set[str]:
    """The names of the links that `folder` should have; none when it cannot have any."""
    files = [(i, e.filename) for i, e in enumerate(entries, 1) if (app.cfg.tracks_dir / e.filename).is_file()]
    if files and folder.is_dir() and not can_link(app.cfg.tracks_dir / files[0][1], folder):
        return set()
    return {app.store.link_name(file, i, len(entries)) for i, file in files}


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
            folder = app.store.folder(name)
            expected = _expected(app, entries, folder)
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
            wanted = {same_file(link) for link in expected}
            missing = wanted - {same_file(link) for link in present}
            stray = {link.name for link in app.store.links(name) if same_file(link.name) not in wanted}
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
