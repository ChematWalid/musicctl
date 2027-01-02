"""Whether the library lock is held right now (a sync in progress or a stuck process)."""

from __future__ import annotations

from ..app import App
from ..core.lock import LOCK_FILENAME, LibraryBusyError, library_lock
from ..platform.reading import read_text
from .base import CHECKS, Finding, NoFix


class LockCheck(NoFix):
    """Reports a held lock with the holder's pid (flock locks vanish with their process)."""

    name = "lock"
    description = "Library lock is free"

    def run(self, app: App) -> list[Finding]:
        """Info finding when another process holds the lock."""
        try:
            with library_lock(app.cfg.state_dir, timeout=0):
                return []
        except LibraryBusyError:
            pid = read_text(app.cfg.state_dir / LOCK_FILENAME).strip()
            who = f" (process {pid})" if pid else ""
            text = f"Something is changing the library now{who}. Check again when it is done."
            return [Finding(self.name, "info", text, action="show_activity")]


CHECKS.register("lock", LockCheck())
