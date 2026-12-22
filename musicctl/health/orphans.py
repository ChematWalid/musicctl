"""Audio files no playlist uses."""

from __future__ import annotations

from ..app import App
from ..core.naming import AUDIO_EXTENSIONS
from ..ui.plural import count
from .base import CHECKS, Finding, NoFix


class OrphansCheck(NoFix):
    """Reports (never deletes) tracks outside every playlist; `sync --prune-orphans` removes them."""

    name = "orphans"
    description = "Tracks that no playlist references"

    def run(self, app: App) -> list[Finding]:
        """One summary finding when orphans exist."""
        tracks = app.cfg.tracks_dir
        referenced = {e.filename for name in app.store.names() for e in app.store.load(name)}
        orphans = (
            sorted(
                p.name
                for p in tracks.iterdir()
                if p.suffix.lower() in AUDIO_EXTENSIONS and p.name not in referenced
            )
            if tracks.is_dir()
            else []
        )
        if not orphans:
            return []
        preview = ", ".join(orphans[:3]) + ("..." if len(orphans) > 3 else "")
        return [
            Finding(
                self.name,
                "info",
                f"{count(len(orphans), 'song')} in no playlist: {preview} (remove with `musicctl sync --prune-orphans`)",
            )
        ]


CHECKS.register("orphans", OrphansCheck())
