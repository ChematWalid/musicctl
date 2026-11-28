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
