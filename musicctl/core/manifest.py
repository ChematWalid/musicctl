"""Manifest of locally added/pinned tracks so spotify-sync preserves them."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..errors import MusicctlError
from ..platform.files import replace
from ..platform.reading import read_if_there
from .models import PlaylistEntry


class ManifestError(MusicctlError):
    """Raised when `local_additions.json` exists but cannot be parsed."""


def manifest_path(state_dir: Path) -> Path:
    return state_dir / "local_additions.json"


def load_manifest(state_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Load `{playlist_name: [entry, ...]}` from `local_additions.json`."""
    path = manifest_path(state_dir)
    if (text := read_if_there(path)) is None:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ManifestError(
            f"Cannot read {path}: {exc}. Fix or move the file; refusing to overwrite pinned songs."
        ) from exc
    if not isinstance(data, dict):
        raise ManifestError(f"{path} must contain a JSON object, got {type(data).__name__}.")
    return {str(k): list(v) for k, v in data.items() if isinstance(v, list)}


def save_manifest(state_dir: Path, data: dict[str, list[dict[str, Any]]]) -> None:
    """Atomically write `local_additions.json`."""
    state_dir.mkdir(parents=True, exist_ok=True)
    path = manifest_path(state_dir)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    replace(tmp, path)


def pin_track(
    state_dir: Path,
    playlist: str,
    filename: str,
    title: str,
    duration: int,
    position: str | int = "end",
) -> None:
    """Record a locally added track so daily spotify-sync keeps it."""
    pin_tracks(state_dir, playlist, [(PlaylistEntry(duration, title, filename), position)])


def pin_tracks(state_dir: Path, playlist: str, pins: list[tuple[PlaylistEntry, str | int]]) -> None:
    """Record several `(entry, position)` pins with one write; a file pinned again is replaced."""
    if not pins:
        return
    data = load_manifest(state_dir)
    new = {
        entry.filename: {
            "file": entry.filename,
            "title": entry.label,
            "duration": entry.duration,
            "position": position,
            "added_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        for entry, position in pins
    }
    data[playlist] = [e for e in data.get(playlist, []) if e.get("file") not in new] + list(new.values())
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
