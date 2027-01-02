"""Playlist folders whose links do not match their `.m3u8`."""

from __future__ import annotations

from pathlib import Path

from ..app import App
from ..core.fsutil import LINK_MODES, NO_LINKS
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..platform.links import can_link
from ..platform.names import same_file
from ..ui.plural import count
from .base import CHECKS, Finding

REPAIR = (
    "The repair makes the links in the folder of the playlist again, and deletes those that do not belong there. "
    "No song goes."
)


def _expected(app: App, entries: list[PlaylistEntry], folder: Path) -> set[str]:
    """The names of the links that `folder` should have; none when it cannot have any."""
    files = [(i, e.filename) for i, e in enumerate(entries, 1) if (app.cfg.tracks_dir / e.filename).is_file()]
    if files and folder.is_dir() and not can_link(app.cfg.tracks_dir / files[0][1], folder):
        return set()
    return {app.store.link_name(file, i, len(entries)) for i, file in files}


def _unplugged(app: App, entries: list[PlaylistEntry]) -> set[str]:
    """The names of the links to songs that `lost-links` tells about: no new link would lead anywhere."""
    songs = [(i, app.cfg.tracks_dir / e.filename) for i, e in enumerate(entries, 1)]
    return {
        same_file(app.store.link_name(song.name, i, len(entries)))
        for i, song in songs
        if song.is_symlink() and not song.exists()
    }


def _told(missing: set[str], stray: set[str], broken: set[str]) -> str:
    """How many links are wrong, and in which way."""
    ways = (
        (len(missing), "is missing", "are missing"),
        (len(stray), "does not belong there", "do not belong there"),
        (len(broken), "leads nowhere", "lead nowhere"),
    )
    told = [(number, one if number == 1 else several) for number, one, several in ways if number]
    first, *rest = told
    return ", ".join(
        [f"{count(first[0], 'link')} {first[1]}", *(f"{number} {is_so}" for number, is_so in rest)]
    )


class PlaylistLinksCheck:
    """Each playlist folder links exactly the playlist's tracks."""

    name = "playlist-links"
    description = "Playlist folders match their playlists (hardlinks/symlinks)"

    def run(self, app: App) -> list[Finding]:
        """Missing, stray or broken links per playlist."""
        if app.cfg.link_mode not in LINK_MODES:
            return self._unknown_mode(app.cfg.link_mode)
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
            unplugged = _unplugged(app, entries)
            broken = {link for link in broken if same_file(link) not in unplugged}
            wanted = {same_file(link) for link in expected}
            missing = wanted - {same_file(link) for link in present}
            stray = {
                link.name for link in app.store.links(name) if same_file(link.name) not in wanted | unplugged
            }
            if missing or stray or broken:
                findings.append(
                    Finding(
                        self.name,
                        "warning",
                        f"The folder of {name} does not match its playlist: {_told(missing, stray, broken)}.",
                        name,
                        True,
                        advice=REPAIR,
                    )
                )
        return findings

    def _unknown_mode(self, mode: str) -> list[Finding]:
        if mode == NO_LINKS:
            return []
        modes = f"{', '.join(LINK_MODES)} or {NO_LINKS}"
        text = f"Playlists have no folders, since sync.link_mode is {mode!r}. It can be {modes}."
        return [Finding(self.name, "warning", text, action="edit_settings", setting="sync.link_mode")]

    def fix(self, app: App, findings: list[Finding]) -> int:
        """Re-save each playlist, which recreates and prunes links."""
        for finding in findings:
            app.store.save(finding.subject, app.store.load(finding.subject))
        return len(findings)


CHECKS.register("playlist-links", PlaylistLinksCheck())
