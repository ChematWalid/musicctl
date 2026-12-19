"""Matching local tracks to a media server's items, with a persistent filename -> id cache."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePath

from ..core.fsutil import atomic_write_text
from ..core.models import PlaylistEntry
from ..core.naming import normalize_key

log = logging.getLogger("musicctl")

IDS_PER_REQUEST = 100  # ids travel in the URL; servers reject request lines over 8 KB


@dataclass(frozen=True)
class Candidate:
    """A server item that might be the local track."""

    item_id: str
    title: str
    artist: str
    path: str = ""


def pick_match(entry: PlaylistEntry, candidates: list[Candidate]) -> str | None:
    """Same filename first; otherwise title and primary artist both contained in the local label."""
    for c in candidates:
        if c.path and PurePath(c.path).name == entry.filename:
            return c.item_id
    label = normalize_key(entry.label)
    for c in candidates:
        title, artist = normalize_key(c.title), normalize_key(c.artist.split(",")[0])
        if title and title in label and (not artist or artist in label):
            return c.item_id
    return None


def search_text(entry: PlaylistEntry) -> str:
    """Query for a server search: the label's title part (most selective), else the label."""
    _artist, sep, title = entry.label.partition(" - ")
    return title.strip() if sep else entry.label


class IdCache:
    """`<state_dir>/<service>_ids.json`: local filename -> server item id."""

    def __init__(self, state_dir: Path, service: str) -> None:
        self.path = state_dir / f"{service}_ids.json"
        self.ids: dict[str, str] = {}
        if self.path.is_file():
            try:
                self.ids = {
                    str(k): str(v) for k, v in json.loads(self.path.read_text(encoding="utf-8")).items()
                }
            except (OSError, json.JSONDecodeError) as exc:
                log.warning("Rebuilding unreadable %s: %s", self.path, exc)

    def match(
        self,
        entries: list[PlaylistEntry],
        find: Callable[[PlaylistEntry], str | None],
        existing: Callable[[set[str]], set[str]],
    ) -> dict[str, str]:
        """
        Filename -> server id for the `entries` the server has.

        Cached ids that `existing` no longer returns (item deleted, library rescanned) are searched again.
        """
        cached = {e.filename: self.ids[e.filename] for e in entries if e.filename in self.ids}
        valid = existing(set(cached.values())) if cached else set()
        found: dict[str, str] = {}
        for entry in {e.filename: e for e in entries}.values():
            item_id = cached.get(entry.filename)
            if item_id not in valid:
                item_id = find(entry)
            if item_id:
                found[entry.filename] = self.ids[entry.filename] = item_id
            else:
                self.ids.pop(entry.filename, None)
        return found

    def save(self) -> None:
        """Persist the cache."""
        atomic_write_text(self.path, json.dumps(self.ids, indent=2, ensure_ascii=False, sort_keys=True))
