"""The players of this computer learn of a like a moment later, once for many: an app does not wait for them."""

from __future__ import annotations

import logging
import threading

from ..app import App
from ..errors import MusicctlError

log = logging.getLogger("musicctl")

DELAY_SECONDS = 2.0


class Refresher:
    """Refreshes playlists in the players. What was told is still done when the server stops meanwhile."""

    def __init__(self, app: App) -> None:
        self._app = app
        self._lock = threading.Lock()
        self._waiting: set[str] = set()

    def tell(self, playlist: str) -> None:
        """`playlist` changed."""
        with self._lock:
            if not self._waiting:
                threading.Timer(DELAY_SECONDS, self._refresh).start()
            self._waiting.add(playlist)

    def _refresh(self) -> None:
        with self._lock:
            playlists, self._waiting = sorted(self._waiting), set()
        try:
            self._app.refresh(playlists)
        except (MusicctlError, OSError) as exc:
            log.warning("phone: the players were not refreshed: %s", type(exc).__name__)
