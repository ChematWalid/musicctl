"""Remembers lookups that found nothing, so syncs do not ask the same services again every day."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..core.lock import brief_lock
from ..platform.reading import read_json_if_there

log = logging.getLogger("musicctl")

RETRY_AFTER = timedelta(days=30)


class MissCache:
    """`<state_dir>/<name>.json`: key -> time of the last unsuccessful lookup. Several runs may note at the same time."""

    def __init__(self, state_dir: Path, name: str, now: datetime | None = None) -> None:
        self.path = state_dir / f"{name}.json"
        self.now = now or datetime.now(UTC)
        self.items = self._stored()
        self._looked_up: set[str] = set()

    def _stored(self) -> dict[str, str]:
        try:
            return dict(read_json_if_there(self.path, {}))
        except ValueError as exc:
            log.warning("Resetting unreadable %s: %s", self.path, exc)
            return {}

    def recently_missed(self, key: str) -> bool:
        """True when `key` was looked up without success in the last 30 days."""
        stamp = self.items.get(key)
        return stamp is not None and self.now - datetime.fromisoformat(stamp) < RETRY_AFTER

    def miss(self, key: str) -> None:
        """Record an unsuccessful lookup."""
        self._looked_up.add(key)
        self.items[key] = self.now.isoformat(timespec="seconds")

    def hit(self, key: str) -> None:
        """Forget a key that was finally found."""
        self._looked_up.add(key)
        self.items.pop(key, None)

    def save(self) -> None:
        """Persist what was looked up here, together with what other runs saved meanwhile."""
        with brief_lock(self.path.with_suffix(".lock")):
            others = {key: at for key, at in self._stored().items() if key not in self._looked_up}
            self.items = others | {key: at for key, at in self.items.items() if key in self._looked_up}
            atomic_write_text(self.path, json.dumps(self.items, indent=1, ensure_ascii=False, sort_keys=True))
        self._looked_up = set()
