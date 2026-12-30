"""
The playlists that the user keeps at the top: `favourites.json` in the state directory.

Commands call that "pin". The code does not: there, a pin is a track that a sync keeps (`manifest.py`).
"""

from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path

from ..platform.reading import read_json_if_there
from .damaged import DamagedFileError
from .fsutil import atomic_write_text

FILENAME = "favourites.json"
HOLDS = "which playlists you keep at the top"
LOST = "No playlist is at the top then, until you pin them again."


def favourites_path(state_dir: Path) -> Path:
    """Where the names are kept."""
    return state_dir / FILENAME


def load_favourites(state_dir: Path) -> set[str]:
    """
    The names of the favourite playlists.

    Raises:
        DamagedFileError: If the file is damaged: it is not taken for an empty one, which would be saved.
    """
    path = favourites_path(state_dir)
    try:
        names = read_json_if_there(path, [])
    except ValueError as exc:
        raise DamagedFileError(path, HOLDS, LOST, exc) from exc
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise DamagedFileError(path, HOLDS, LOST, "it is no list of names")
    return set(names)


def _save(state_dir: Path, names: Collection[str]) -> None:
    atomic_write_text(
        favourites_path(state_dir),
        json.dumps(sorted(names), indent=2, ensure_ascii=False) + "\n",
        lasting=True,
    )


def set_favourites(state_dir: Path, names: Collection[str], favourite: bool) -> None:
    """Make the playlists `names` favourites, or no longer."""
    before = load_favourites(state_dir)
    after = before | set(names) if favourite else before - set(names)
    if after != before:
        _save(state_dir, after)


def rename_favourite(state_dir: Path, old: str, new: str) -> None:
    """`new` is a favourite if `old` was one, which is none any more."""
    before = load_favourites(state_dir)
    after = before - {old, new} | ({new} if old in before else set())
    if after != before:
        _save(state_dir, after)
