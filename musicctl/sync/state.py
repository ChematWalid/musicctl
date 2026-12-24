"""
`synced_playlists.json`: which playlists each source created, so only those are ever auto-removed.

Under `ADDRESSES` it has the local name of each address, since playlists on a service may have one name.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ..core.fsutil import atomic_write_text
from ..platform.reading import read_json_if_there

log = logging.getLogger("musicctl")

FILENAME = "synced_playlists.json"
ADDRESSES = "addresses"


class SyncedPlaylists:
    """Per-source record of playlist names written by the last successful sync."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / FILENAME

    def _load(self) -> dict[str, Any]:
        try:
            data = read_json_if_there(self.path, {})
        except ValueError as exc:
            log.warning("Ignoring unreadable %s: %s", self.path, exc)
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, Any]) -> None:
        atomic_write_text(self.path, json.dumps(data, indent=2, ensure_ascii=False))

    def _read(self) -> dict[str, list[str]]:
        data = self._load()
        return {str(k): [str(n) for n in v] for k, v in data.items() if isinstance(v, list)}

    def get(self, source: str) -> list[str]:
        """Names `source` synced last time (empty if never recorded)."""
        return self._read().get(source, [])

    def set(self, source: str, names: list[str]) -> None:
        """Record the names `source` just synced."""
        self._save(self._load() | {source: sorted(names)})

    def addresses(self, source: str) -> dict[str, str]:
        """The local name of each playlist of `source`, by its address there."""
        known = self._load().get(ADDRESSES, {})
        return dict(known.get(source, {})) if isinstance(known, dict) else {}

    def set_addresses(self, source: str, names: dict[str, str]) -> None:
        """Remember the names for the next sync of `source`."""
        data = self._load()
        self._save(data | {ADDRESSES: data.get(ADDRESSES, {}) | {source: names}})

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
