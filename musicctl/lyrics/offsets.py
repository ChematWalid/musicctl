"""How much earlier or later the lyrics of a song have to come."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ..core.fsutil import atomic_write_text

log = logging.getLogger("musicctl")


class Offsets:
    """Per-track timing corrections (`lyrics_offsets.json`), seconds added to the position."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "lyrics_offsets.json"
        try:
            self.values: dict[str, float] = (
                json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
            )
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Ignoring unreadable %s: %s", self.path, exc)
            self.values = {}

    def get(self, track: str) -> float:
        """Offset for `track` (0 when unset)."""
        return float(self.values.get(track, 0.0))

    def set(self, track: str, value: float) -> None:
        """Store an offset (0 removes it)."""
        if abs(value) < 1e-6:
            self.values.pop(track, None)
        else:
            self.values[track] = round(value, 2)
        atomic_write_text(self.path, json.dumps(self.values, indent=1, ensure_ascii=False))
