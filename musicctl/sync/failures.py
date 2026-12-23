"""
`download_failures.json`: tracks that keep failing to download (removed upstream, region-locked...).

After `GIVE_UP_AFTER` consecutive failures a track is only retried once per
`RETRY_INTERVAL`, so daily syncs stay fast and do not report the same failures forever.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..platform.reading import read_if_there

log = logging.getLogger("musicctl")

FILENAME = "download_failures.json"
GIVE_UP_AFTER = 3
RETRY_INTERVAL = timedelta(days=7)


@dataclass
class Failure:
    """Failure history of one track."""

    label: str
    count: int
    last_attempt: str


class FailureLog:
    """Per-track failure counts keyed by source id."""

    def __init__(self, state_dir: Path, now: datetime | None = None) -> None:
        self.path = state_dir / FILENAME
        self.now = now or datetime.now(UTC)
        self.items: dict[str, Failure] = {}
        if (text := read_if_there(self.path)) is not None:
            try:
                raw = json.loads(text)
                self.items = {k: Failure(**v) for k, v in raw.items()}
            except (json.JSONDecodeError, TypeError) as exc:
                log.warning("Resetting unreadable %s: %s", self.path, exc)

    def should_skip(self, source_id: str) -> bool:
        """True for a track that failed repeatedly and was tried within the retry interval."""
        failure = self.items.get(source_id)
        if failure is None or failure.count < GIVE_UP_AFTER:
            return False
        return self.now - datetime.fromisoformat(failure.last_attempt) < RETRY_INTERVAL

    def is_known(self, source_id: str) -> bool:
        """Whether the track has failed before."""
        return source_id in self.items

    def record_failure(self, source_id: str, label: str) -> None:
        """Count another failed attempt."""
        previous = self.items.get(source_id)
        self.items[source_id] = Failure(
            label, (previous.count if previous else 0) + 1, self.now.isoformat(timespec="seconds")
        )

    def record_success(self, source_id: str) -> None:
        """Forget a track that finally downloaded."""
        self.items.pop(source_id, None)

    def save(self) -> None:
        """Persist the log."""
        data = {k: vars(v) for k, v in sorted(self.items.items())}
        atomic_write_text(self.path, json.dumps(data, indent=2, ensure_ascii=False))
