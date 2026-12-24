"""Library data kept in memory between the requests of `musicctl serve`."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from ..core.config import MusicConfig
from ..core.progress import StepProgress
from ..core.store import PlaylistStore
from .context import EvalContext

PLAYS_SECONDS = 60.0

Stamp = frozenset[tuple[str, int, int, int]]


def stamp(*dirs: Path) -> Stamp:
    """Name, size, mtime and inode of every file directly in `dirs`."""
    files = set()
    for directory in dirs:
        if not directory.is_dir():
            continue
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    if entry.is_file():
                        st = entry.stat()
                        files.add((entry.path, st.st_size, st.st_mtime_ns, st.st_ino))
                except FileNotFoundError:
                    continue
    return frozenset(files)


def _load_all(context: EvalContext) -> None:
    """Read what the requests need; the lyrics bring the tags and the search index too."""
    _ = context.lyrics, context.playlists
    context.save()


class WarmContext:
    """
    An `EvalContext` that is rebuilt when a file in Tracks/ or a playlist changed.

    Every `get` compares the files on disk, so no change is missed. The play history has no
    file to compare (it may be an online service) and is read again after `PLAYS_SECONDS`.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stamp: Stamp = frozenset()
        self._context: EvalContext | None = None
        self._plays_read = 0.0

    def get(self, cfg: MusicConfig, store: PlaylistStore, progress: StepProgress) -> EvalContext:
        """
        A context for one request.

        The stamp is taken before reading, so that a change made meanwhile causes another round.
        """
        with self._lock:
            found = stamp(cfg.tracks_dir, cfg.playlists_dir)
            if self._context is None or found != self._stamp:
                fresh = EvalContext(cfg, store, progress=progress)
                if self._context is not None:
                    fresh.tag_cache = self._context.tag_cache
                _load_all(fresh)
                if self._context is not None:
                    fresh.keep_plays_of(self._context)
                self._context, self._stamp = fresh, found
            if time.monotonic() - self._plays_read > PLAYS_SECONDS:
                self._context.forget_plays()
                self._plays_read = time.monotonic()
            return self._context.view(progress)
