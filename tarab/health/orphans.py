"""Audio files no playlist uses, and that a sync may delete."""

from __future__ import annotations

from ..app import App
from ..services.daily_runs import never_pruned
from ..sync.orphans import orphans, used_files
from ..ui.plural import count
from .base import CHECKS, Finding, NoFix

ADVICE = "Add them to a playlist to keep them."


class OrphansCheck(NoFix):
    """Reports (never deletes) tracks outside every playlist; `sync --prune-orphans` removes them."""

    name = "orphans"
    description = "Songs that no playlist references"

    def run(self, app: App) -> list[Finding]:
        """One summary finding when orphans exist."""
        kept = used_files(app.store, {}) | never_pruned(app.cfg.state_dir, app.store.exists)
        found = [path.name for path in orphans(app.cfg.tracks_dir, kept)]
        if not found:
            return []
        preview = ", ".join(found[:3]) + ("..." if len(found) > 3 else "")
        return [
            Finding(
                self.name,
                "info",
                f"{count(len(found), 'song')} in no playlist: {preview}",
                action="prune_orphans",
                advice=ADVICE,
            )
        ]


CHECKS.register("orphans", OrphansCheck())
