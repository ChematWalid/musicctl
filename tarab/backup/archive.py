"""Reading a backup, with every byte and name checked before anything is changed."""

from __future__ import annotations

import json
import stat
import tomllib
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import PlaylistEntry
from ..core.pictures import MAX_IMAGE_BYTES
from ..core.playlist_covers import IMAGE, image_name
from ..errors import TarabError
from ..formats.m3u import M3U
from ..themes.file import ENDING, MAX_BYTES, why_not
from ..themes.file import parse as parse_theme
from .layout import (
    CONFIG,
    FORMAT,
    MANIFEST,
    MAX_TEXT_BYTES,
    PICTURES,
    THEMES,
    TRACK_SUFFIXES,
    is_state,
    name_problem,
    shown,
)
from .state import parse_state


@dataclass
class Contents:
    """
    A checked archive.

    Attributes:
        themes_not_used: Why this version cannot read a theme, by the name of its file.
        tracks: Name of the file and its modification time.
        pictures: Those of playlists, by the name of the file.
    """

    config_text: str | None = None
    playlists: dict[str, list[PlaylistEntry]] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    themes: dict[str, str] = field(default_factory=dict)
    themes_not_used: dict[str, str] = field(default_factory=dict)
    tracks: dict[str, float] = field(default_factory=dict)
    pictures: dict[str, bytes] = field(default_factory=dict)


def _check_member(info: zipfile.ZipInfo) -> None:
    """Raises ValueError unless `info` is a regular file at one of the expected places."""
    folder, _, name = info.filename.rpartition("/")
    kind = stat.S_IFMT(info.external_attr >> 16)
    allowed = {
        "": name in (MANIFEST, CONFIG),
        "playlists": name.endswith(".m3u8") and not name_problem(name[: -len(".m3u8")]),
        THEMES: name.endswith(ENDING) and not name_problem(name[: -len(ENDING)]),
        PICTURES: IMAGE.fullmatch(name) is not None and info.file_size <= MAX_IMAGE_BYTES,
        "state": is_state(name),
        "tracks": Path(name).suffix.lower() in TRACK_SUFFIXES,
    }
    if (
        info.orig_filename != info.filename
        or kind not in (0, stat.S_IFREG)
        or name_problem(name)
        or not allowed.get(folder, False)
    ):
        raise ValueError(f"unexpected entry {info.orig_filename!r}")
    if folder != "tracks" and info.file_size > MAX_TEXT_BYTES:
        raise ValueError(f"{info.filename} is too large")


def _check_listing(zf: zipfile.ZipFile) -> dict[str, dict[str, float]]:
    """Files named in `backup.json`, once they are known to match the archive exactly and be undamaged."""
    members = zf.infolist()
    for info in members:
        _check_member(info)
    names = [m.filename for m in members]
    if len(set(names)) != len(names):
        raise ValueError("the same file occurs twice")
    if MANIFEST not in names:
        raise ValueError("not a Tarab backup")
    about = json.loads(zf.read(MANIFEST))
    if about["format"] != FORMAT:
        raise ValueError(f"format {about['format']!r} needs another version of Tarab")
    listing: dict[str, dict[str, float]] = about["files"]
    found = {m.filename: m.file_size for m in members if m.filename != MANIFEST}
    if {name: item["size"] for name, item in listing.items()} != found:
        raise ValueError("files are missing or were changed")
    if damaged := zf.testzip():
        raise ValueError(f"{damaged} is damaged")
    return listing


def _read_theme(name: str, data: bytes, contents: Contents) -> None:
    """One that this version cannot read, such as one of a newer version, does not stop the others."""
    try:
        if len(data) > MAX_BYTES:
            raise ValueError(f"it is larger than {MAX_BYTES // 1024} KB")
        parse_theme(data)
        contents.themes[name] = data.decode("utf-8")
    except ValueError as exc:
        contents.themes_not_used[name] = why_not(exc)


def _picture(name: str, data: bytes) -> bytes:
    if image_name(data) != name:
        raise ValueError(f"{name} is another picture")
    return data


def _read(zf: zipfile.ZipFile) -> Contents:
    listing = _check_listing(zf)
    contents = Contents()
    for name in listing:
        folder, _, base = name.rpartition("/")
        if folder == "tracks":
            mtime = float(listing[name]["mtime"])
            if not 0 <= mtime < 2**40:
                raise ValueError(f"{name} has an impossible date")
            contents.tracks[base] = mtime
            continue
        if folder == THEMES:
            _read_theme(base, zf.read(name), contents)
            continue
        if folder == PICTURES:
            contents.pictures[base] = _picture(base, zf.read(name))
            continue
        text = zf.read(name).decode("utf-8")
        if folder == "state":
            contents.state[base] = parse_state(base, text)
        elif folder == "playlists":
            entries = M3U.loads(text)
            if bad := next((e.path_str for e in entries if name_problem(e.filename)), None):
                raise ValueError(f"{name} contains the path {bad!r}")
            contents.playlists[base[: -len(".m3u8")]] = entries
        else:
            tomllib.loads(text)
            contents.config_text = text
    return contents


def read_archive(zf: zipfile.ZipFile) -> Contents:
    """
    Check every byte and name in the archive.

    Encrypted entries and absurd nesting raise `RuntimeError`.

    Raises:
        TarabError: If anything is damaged, unexpected or unsafe.
    """
    try:
        return _read(zf)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,
        EOFError,
        OSError,
        zlib.error,
        zipfile.BadZipFile,
    ) as exc:
        raise TarabError(f"Cannot restore {zf.filename}: {shown(str(exc))}. Nothing was changed.") from exc
