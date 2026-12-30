"""Names in a backup, which may be from anybody: without what cannot be seen and changes what is around it."""

from __future__ import annotations

import tomllib
from collections.abc import Collection
from pathlib import Path
from typing import Any

from ..core.naming import sanitize_filename
from ..core.toml import dump_toml
from ..themes.file import ENDING
from ..themes.store import ready
from .archive import Contents
from .layout import shown


def _clean(names: Collection[str], there: Collection[str], taken: Collection[str] = ()) -> dict[str, str]:
    """
    Another name for each that cannot be shown as it is.

    Those that are `there` stay: the user has them already. No two get one name.
    """
    odd = [name for name in names if shown(name) != name and name not in there]
    used = {name.casefold() for name in {*names, *taken}.difference(odd)}
    found = {}
    for name in odd:
        clean = free = sanitize_filename(shown(name), "Unnamed")
        number = 2
        while free.casefold() in used:
            free, number = f"{clean} ({number})", number + 1
        used.add(free.casefold())
        found[name] = free
    return found


def _renamed(value: Any, names: dict[str, str]) -> Any:
    """The same with the new names, wherever an old one is a whole text."""
    if isinstance(value, dict):
        return {names.get(key, key): _renamed(it, names) for key, it in value.items()}
    if isinstance(value, list):
        return [_renamed(it, names) for it in value]
    return names.get(value, value) if isinstance(value, str) else value


def clean_playlists(contents: Contents, there: Collection[str]) -> None:
    """Give playlists names that can be shown, also in the state, such as for their pins."""
    if names := _clean(contents.playlists, there):
        contents.playlists = {names.get(name, name): it for name, it in contents.playlists.items()}
        contents.state = {file: _renamed(data, names) for file, data in contents.state.items()}


def clean_themes(contents: Contents, there: Collection[str]) -> None:
    """Give themes names that can be shown, also in the settings."""
    own = [Path(file).stem for file in contents.themes]
    if not (names := _clean(own, there, [theme.name for theme in ready()])):
        return
    files = {f"{old}{ENDING}": f"{new}{ENDING}" for old, new in names.items()}
    contents.themes = {files.get(file, file): text for file, text in contents.themes.items()}
    if contents.config_text is not None:
        settings = tomllib.loads(contents.config_text)
        if isinstance(gui := settings.get("gui"), dict) and (new := _renamed(gui, names)) != gui:
            contents.config_text = dump_toml({**settings, "gui": new})
