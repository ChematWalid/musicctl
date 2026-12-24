"""The library while the server runs: read once, and again when it changed."""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from dataclasses import replace

from ..app import App
from ..smart.tags import Tags
from ..smart.warm import WarmContext
from .catalogue import Catalogue, read_catalogue
from .refreshing import Refresher

LOOK_SECONDS = 5.0
"""How long nobody looks whether a file changed: an app asks for hundreds of covers at once."""
PLAYS_SECONDS = 60.0
"""How old the numbers of plays may be."""


class Library:
    """Gives the newest `Catalogue`."""

    def __init__(self, app: App) -> None:
        self.app = replace(app, warm=app.warm or WarmContext(), interactive=False)
        self.players = Refresher(self.app)
        self._lock = threading.Lock()
        self._catalogue: Catalogue | None = None
        self._tags: Mapping[str, Tags] = {}
        self._looked = 0.0
        self._read = 0.0

    def now(self) -> Catalogue:
        """The library as it was at most `LOOK_SECONDS` ago. The first time it may take a while."""
        with self._lock:
            now = time.monotonic()
            if self._catalogue is None or now - self._looked >= LOOK_SECONDS:
                self._look(now)
            assert self._catalogue is not None
            return self._catalogue

    def forget(self) -> None:
        """Look again at the next request: something was changed from here."""
        with self._lock:
            self._looked = time.monotonic() - LOOK_SECONDS

    def _look(self, now: float) -> None:
        """The tags are other ones after every change of a song or a playlist."""
        ctx = self.app.context()
        if self._catalogue is None or ctx.tags is not self._tags or now - self._read >= PLAYS_SECONDS:
            self._catalogue = read_catalogue(self.app, ctx)
            self._tags, self._read = ctx.tags, now
        self._looked = now
