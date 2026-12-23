"""`synced_playlists.json`: which playlists each source created, so only those are ever auto-removed."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ..core.fsutil import atomic_write_text

log = logging.getLogger("musicctl")

FILENAME = "synced_playlists.json"


class SyncedPlaylists:
    """Per-source record of playlist names written by the last successful sync."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / FILENAME

    def _read(self) -> dict[str, list[str]]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Ignoring unreadable %s: %s", self.path, exc)
            return {}
        return {str(k): [str(n) for n in v] for k, v in data.items() if isinstance(v, list)}

    def get(self, source: str) -> list[str]:
        """Names `source` synced last time (empty if never recorded)."""
        return self._read().get(source, [])

    def set(self, source: str, names: list[str]) -> None:
        """Record the names `source` just synced."""
        data = self._read()
        data[source] = sorted(names)
        atomic_write_text(self.path, json.dumps(data, indent=2, ensure_ascii=False))

    def followed(self) -> dict[str, str]:
        """Playlist -> the source that wrote it in its last sync (the first of several)."""
        return {name: source for source, names in reversed(self._read().items()) for name in names}

    def sources_of(self, playlist: str) -> list[str]:
        """Sources that wrote `playlist` in their last sync."""
        return [source for source, names in self._read().items() if playlist in names]

    def forget(self, playlist: str) -> None:
        """Make `playlist` the user's own: no sync may remove it as deleted on the service."""
        for source in self.sources_of(playlist):
            self.set(source, [n for n in self.get(source) if n != playlist])
