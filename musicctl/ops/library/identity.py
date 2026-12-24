"""Which folders the library was in, to tell an emptied one from the empty place of a disk that is not connected."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from ...core.config import MusicConfig
from ...core.fsutil import atomic_write_text
from ...core.naming import AUDIO_EXTENSIONS
from ...errors import UnreadableError
from ...platform.reading import read_json_if_there

log = logging.getLogger("musicctl")

FILENAME = "library_folders.json"
"""In the state folder: path -> number of that folder on its drive, from when it last had something in it."""


def _known(cfg: MusicConfig) -> dict[str, int]:
    try:
        data = read_json_if_there(cfg.state_dir / FILENAME, {})
    except (UnreadableError, ValueError) as exc:
        log.debug("The folders of the library are not known: %s", exc)
        return {}
    return data if isinstance(data, dict) else {}


def _is_filled(folder: Path) -> bool:
    """Whether it has a song or a playlist."""
    with os.scandir(folder) as entries:
        return any(
            os.path.splitext(entry.name)[1].lower() in AUDIO_EXTENSIONS | {".m3u8"} for entry in entries
        )


def is_empty_place(cfg: MusicConfig, folder: Path) -> bool:
    """Whether `folder` is empty and another one than that which had songs or playlists, under the same path."""
    known = _known(cfg).get(str(folder))
    return known is not None and known != folder.stat().st_ino and not _is_filled(folder)


def remember(cfg: MusicConfig, also_empty: bool = False) -> None:
    """Note which folders these are, as far as there is something in them, or `also_empty` ones."""
    known = _known(cfg)
    try:
        now = {
            str(folder): folder.stat().st_ino
            for folder in (cfg.tracks_dir, cfg.playlists_dir)
            if folder.is_dir() and (also_empty or _is_filled(folder))
        }
        if known | now != known:
            atomic_write_text(cfg.state_dir / FILENAME, json.dumps(known | now, indent=2, ensure_ascii=False))
    except OSError as exc:
        log.debug("The folders of the library are not noted: %s", exc)
