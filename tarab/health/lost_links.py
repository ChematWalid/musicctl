"""Songs that `library add --link` left on another drive, and that are not there any more."""

from __future__ import annotations

from ..app import App
from ..core.naming import AUDIO_EXTENSIONS
from ..ui.plural import count
from .base import CHECKS, Finding, NoFix

ADVICE = "Connect the disk, then check again. If the files are gone, add the songs again."


class LostLinksCheck(NoFix):
    """Names the links in Tracks/ that lead to nothing. They may be on a disk that is not connected."""

    name = "lost-links"
    description = "Linked songs whose file is gone"

    def run(self, app: App) -> list[Finding]:
        """One summary finding when there are any."""
        tracks = app.cfg.tracks_dir
        songs = (
            [p for p in tracks.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS] if tracks.is_dir() else []
        )
        lost = sorted(p.name for p in songs if p.is_symlink() and not p.exists())
        if not lost:
            return []
        preview = ", ".join(lost[:3]) + ("..." if len(lost) > 3 else "")
        text = (
            f"{count(len(lost), 'song')} cannot be played, because the file was deleted or moved, "
            f"or its disk is not connected: {preview}"
        )
        return [Finding(self.name, "warning", text, advice=ADVICE)]


CHECKS.register("lost-links", LostLinksCheck())
