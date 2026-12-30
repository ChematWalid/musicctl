"""`merged_files.json`: duplicate audio files that were merged into another one (old name -> kept name)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..platform.reading import read_json_if_there
from .config import MusicConfig
from .damaged import DamagedFileError
from .fsutil import atomic_write_text
from .models import PlaylistEntry

FILENAME = "merged_files.json"


HOLDS = "which songs were merged because they were there twice"
LOST = "A sync can download the copies again."


def load_merged(state_dir: Path) -> dict[str, str]:
    """Old name -> kept name, as it is noted. Raises `DamagedFileError`."""
    path = state_dir / FILENAME
    try:
        data = read_json_if_there(path, {})
        return {str(old): str(kept) for old, kept in data.items()}
    except (ValueError, AttributeError) as exc:
        raise DamagedFileError(path, HOLDS, LOST, exc) from exc


def merged_files(cfg: MusicConfig) -> dict[str, str]:
    """Old name -> kept name, without files that were put back or whose replacement is gone."""
    return {
        old: kept
        for old, kept in load_merged(cfg.state_dir).items()
        if not (cfg.tracks_dir / old).is_file() and (cfg.tracks_dir / kept).is_file()
    }


def record_merged(state_dir: Path, new: Mapping[str, str]) -> None:
    """Remember merges; earlier merges into a file that is now replaced follow it."""
    data = {old: new.get(kept, kept) for old, kept in load_merged(state_dir).items()} | dict(new)
    for kept in new.values():
        data.pop(kept, None)
    atomic_write_text(state_dir / FILENAME, json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True))


def repoint(entries: list[PlaylistEntry], merged: Mapping[str, str]) -> list[PlaylistEntry]:
    """`entries` with merged files replaced by the kept one, dropped if the playlist already has that."""
    present = {e.filename for e in entries}
    result = []
    for entry in entries:
        kept = merged.get(entry.filename)
        if kept is None:
            result.append(entry)
        elif kept not in present:
            present.add(kept)
            result.append(replace(entry, path_str=str(Path(entry.path_str).with_name(kept))))
    return result


def repoint_pins(pins: list[dict[str, Any]], merged: Mapping[str, str]) -> list[dict[str, Any]]:
    """The same for the pins of one playlist."""
    present = {pin.get("file") for pin in pins}
    result = []
    for pin in pins:
        kept = merged.get(str(pin.get("file")))
        if kept is None:
            result.append(pin)
        elif kept not in present:
            present.add(kept)
            result.append({**pin, "file": kept})
    return result
