"""
The playlists that the user keeps at the top: `favourites.json` in the state directory.

Commands call that "pin". The code does not: there, a pin is a track that a sync keeps (`manifest.py`).
"""

from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path

from ..errors import MusicctlError
from ..platform.reading import read_if_there
from .fsutil import atomic_write_text


class FavouritesError(MusicctlError):
    """`favourites.json` exists but cannot be read."""


def favourites_path(state_dir: Path) -> Path:
    """Where the names are kept."""
    return state_dir / "favourites.json"


def load_favourites(state_dir: Path) -> set[str]:
    """
    The names of the favourite playlists.

    Raises:
        FavouritesError: If the file is damaged: it is not taken for an empty one, which would be saved.
    """
    path = favourites_path(state_dir)
    if (text := read_if_there(path)) is None:
        return set()
    try:
        names = json.loads(text)
    except ValueError as exc:
        raise FavouritesError(f"Cannot read {path}: {exc}. Fix or delete the file.") from exc
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise FavouritesError(f"{path} must contain a list of playlist names. Fix or delete the file.")
    return set(names)


def _save(state_dir: Path, names: Collection[str]) -> None:
    atomic_write_text(
        favourites_path(state_dir), json.dumps(sorted(names), indent=2, ensure_ascii=False) + "\n"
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
