"""`tracks_index.json`: remote track id -> filename in `Tracks/` (a rebuildable cache)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..platform.reading import read_if_there

log = logging.getLogger("musicctl")

INDEX_FILENAME = "tracks_index.json"


def load_index(state_dir: Path) -> dict[str, str]:
    """Load the index; an unreadable file is logged and rebuilt from disk matches."""
    path = state_dir / INDEX_FILENAME
    if (text := read_if_there(path)) is None:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        log.warning("Could not read the index of the songs (%s), rebuilding: %s", path, exc)
        return {}
    return {str(k): str(v) for k, v in data.items()}


def save_index(state_dir: Path, index: dict[str, str]) -> None:
    """Atomically write the index (sorted for stable diffs)."""
    atomic_write_text(
        state_dir / INDEX_FILENAME, json.dumps(index, indent=2, ensure_ascii=False, sort_keys=True)
    )
