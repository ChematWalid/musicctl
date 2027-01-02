"""Manifest of locally added/pinned tracks so spotify-sync preserves them."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..platform.reading import read_json_if_there
from ..platform.writing import atomic_write_text
from .damaged import DamagedFileError
from .models import PlaylistEntry

HOLDS = "which songs you added to playlists yourself"
LOST = "Some songs that a sync brought may stay in the playlist until you unpin them."


def manifest_path(state_dir: Path) -> Path:
    return state_dir / "local_additions.json"


def load_manifest(state_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Load `{playlist_name: [entry, ...]}` from `local_additions.json`. Raises `DamagedFileError`."""
    path = manifest_path(state_dir)
    try:
        data = read_json_if_there(path, {})
    except ValueError as exc:
        raise DamagedFileError(path, HOLDS, LOST, exc) from exc
    if not isinstance(data, dict):
        raise DamagedFileError(path, HOLDS, LOST, "it is no JSON object")
    return {str(k): list(v) for k, v in data.items() if isinstance(v, list)}


def save_manifest(state_dir: Path, data: dict[str, list[dict[str, Any]]]) -> None:
    """Atomically write `local_additions.json`."""
    text = json.dumps(data, indent=2, ensure_ascii=False)
    atomic_write_text(manifest_path(state_dir), text, lasting=True)


def pin_track(
    state_dir: Path,
    playlist: str,
    filename: str,
    title: str,
    duration: int,
    position: str | int,
    ahead_of: str = "",
) -> None:
    """Record a locally added track so daily spotify-sync keeps it."""
    pin_tracks(state_dir, playlist, [(PlaylistEntry(duration, title, filename), position)], ahead_of)


def pin_row(entry: PlaylistEntry, position: str | int) -> dict[str, Any]:
    """The pin of `entry`, made now."""
    return {
        "file": entry.filename,
        "title": entry.label,
        "duration": entry.duration,
        "position": position,
        "added_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def pin_tracks(
    state_dir: Path, playlist: str, pins: list[tuple[PlaylistEntry, str | int]], ahead_of: str = ""
) -> None:
    """
    Record several `(entry, position)` pins with one write; a file pinned again is replaced.

    A sync inserts them one after another, so of two pins at the start the later one comes first. `ahead_of` is
    the file whose pin they are recorded before (default: they are the last).
    """
    if not pins:
        return
    data = load_manifest(state_dir)
    new = {entry.filename: pin_row(entry, position) for entry, position in pins}
    kept = [e for e in data.get(playlist, []) if e.get("file") not in new]
    place = next((i for i, e in enumerate(kept) if e.get("file") == ahead_of), len(kept))
    data[playlist] = [*kept[:place], *new.values(), *kept[place:]]
    save_manifest(state_dir, data)


def set_pins(state_dir: Path, playlist: str, pins: list[dict[str, Any]]) -> None:
    """Replace all pins of `playlist`."""
    data = load_manifest(state_dir)
    data.pop(playlist, None)
    save_manifest(state_dir, data | ({playlist: pins} if pins else {}))


def unpin_track(state_dir: Path, playlist: str, filename: str) -> bool:
    """Remove a track from the local-additions manifest. Returns True if removed."""
    data = load_manifest(state_dir)
    entries = data.get(playlist, [])
    new_entries = [e for e in entries if e.get("file") != filename]
    if len(new_entries) == len(entries):
        return False
    if new_entries:
        data[playlist] = new_entries
    else:
        data.pop(playlist, None)
    save_manifest(state_dir, data)
    return True
