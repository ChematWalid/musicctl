"""Songs of the synced playlists that could not be downloaded."""

from __future__ import annotations

from ..app import App
from ..sync.failures import FailureLog
from .base import CHECKS, Finding, NoFix


class MissingSongsCheck(NoFix):
    """Names each song that a sync could not download, until it is there or gone from the playlist."""

    name = "missing-songs"
    description = "Songs that a sync could not download, and why"

    def run(self, app: App) -> list[Finding]:
        """One finding for each song."""
        failures = FailureLog(app.cfg.state_dir).items.values()
        return [Finding(self.name, "warning", f.describe(), f.label, song=f.told()) for f in failures]


CHECKS.register("missing-songs", MissingSongsCheck())
