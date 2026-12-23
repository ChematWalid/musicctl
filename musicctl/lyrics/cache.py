"""Remembers lookups that found nothing, so syncs do not ask the same services again every day."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..platform.reading import read_if_there

log = logging.getLogger("musicctl")

RETRY_AFTER = timedelta(days=30)


class MissCache:
    """`<state_dir>/<name>.json`: key -> time of the last unsuccessful lookup."""

    def __init__(self, state_dir: Path, name: str, now: datetime | None = None) -> None:
        self.path = state_dir / f"{name}.json"
        self.now = now or datetime.now(UTC)
        self.items: dict[str, str] = {}
        if (text := read_if_there(self.path)) is not None:
            try:
                self.items = json.loads(text)
            except json.JSONDecodeError as exc:
                log.warning("Resetting unreadable %s: %s", self.path, exc)

    def recently_missed(self, key: str) -> bool:
        """True when `key` was looked up without success in the last 30 days."""
        stamp = self.items.get(key)
        return stamp is not None and self.now - datetime.fromisoformat(stamp) < RETRY_AFTER

    def miss(self, key: str) -> None:
        """Record an unsuccessful lookup."""
        self.items[key] = self.now.isoformat(timespec="seconds")

    def hit(self, key: str) -> None:
        """Forget a key that was finally found."""
        self.items.pop(key, None)

    def save(self) -> None:
        """Persist."""
        atomic_write_text(self.path, json.dumps(self.items, indent=1, ensure_ascii=False, sort_keys=True))
