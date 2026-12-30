"""Files of the state folder with choices of the user."""

from __future__ import annotations

from ..app import App
from ..ops.set_aside import damaged
from .base import CHECKS, Finding, NoFix


class StateFilesCheck(NoFix):
    """What musicctl notes about the library can be read."""

    name = "state-files"
    description = "The files with your choices can be read"

    def run(self, app: App) -> list[Finding]:
        """One finding per damaged file."""
        return [
            Finding(self.name, "error", str(exc), str(exc.path), action=exc.action)
            for exc in damaged(app.cfg.state_dir)
        ]


CHECKS.register("state-files", StateFilesCheck())
