"""Configuration loader shared with spotify-sync."""

from __future__ import annotations

import copy
import os
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..errors import UsageError
from ..platform import folders
from ..platform.reading import read_if_there

DEFAULT_CONFIG_PATH = Path(folders.CONFIG, "config.toml").expanduser()
LEGACY_CONFIG_PATH = Path(folders.OLD_CONFIG, "config.toml").expanduser()


def expand_path(raw: str | Path) -> Path:
    """Expand `~` and resolve to an absolute Path."""
    return Path(os.path.expanduser(str(raw))).resolve()


def _table(raw: dict[str, Any], *keys: str) -> dict[str, Any]:
    node: Any = raw
    for key in keys:
        if not isinstance(node, dict):
            raise ValueError(f"Config key {'.'.join(keys)} is not a table")
        node = node.get(key, {})
    if not isinstance(node, dict):
        raise ValueError(f"Config key {'.'.join(keys)} must be a table, got {type(node).__name__}")
    return node


@dataclass(frozen=True)
class MusicConfig:
    """
    Resolved paths and audio/sync settings.

    Attributes:
        path: The file it was loaded from.
    """

    tracks_dir: Path
    playlists_dir: Path
    state_dir: Path
    mpd_playlists_dir: Path | None
    audio_format: str
    bitrate: str
    link_mode: str
    generate_m3u: bool
    playlist_numbering: bool
    raw: dict[str, Any]
    path: Path | None = None

    def section(self, *keys: str) -> dict[str, Any]:
        """
        Return the nested config table at `keys` (e.g. `section("sinks", "mpd")`), or `{}`.

        Raises:
            ValueError: If a value on the path exists but is not a table.
        """
        return _table(self.raw, *keys)


def resolve_config_path(config_path: Path | None = None) -> Path:
    """Explicit path, else `~/.config/musicctl/config.toml`, else the legacy spotify-sync path."""
    if config_path is not None:
        return config_path.expanduser().resolve()
    if DEFAULT_CONFIG_PATH.is_file() or not LEGACY_CONFIG_PATH.is_file():
        return DEFAULT_CONFIG_PATH
    return LEGACY_CONFIG_PATH


def existing_config_path(config_path: Path | None) -> Path:
    """
    The same, for reading: a missing default config means "all defaults", an explicit one must exist.

    Raises:
        UsageError: If `config_path` is given but is not a file (defaults would be the real library).
    """
    path = resolve_config_path(config_path)
    if config_path is not None and not path.is_file():
        raise UsageError(f"There is no config file at {path}.", action="create_config")
    return path


def load_config(config_path: Path | None = None, must_exist: bool = True) -> MusicConfig:
    """Load config.toml. Without one, defaults apply; see `existing_config_path` for `must_exist`."""
    path = existing_config_path(config_path) if must_exist else resolve_config_path(config_path)
    data: dict[str, Any] = {}
    if (text := read_if_there(path)) is not None:
        data = tomllib.loads(text)
    return replace(config_from_dict(data), path=path)


def config_from_dict(data: dict[str, Any]) -> MusicConfig:
    """
    Build a `MusicConfig` from an already-parsed TOML document (missing keys use defaults).

    Raises:
        ValueError: If `paths`, `download` or `sync` is not a table.
    """
    paths = _table(data, "paths")
    dl = _table(data, "download")
    sync = _table(data, "sync")

    mpd_raw = sync.get("mpd_playlists_dir")
    return MusicConfig(
        tracks_dir=expand_path(paths.get("tracks_dir") or folders.TRACKS),
        playlists_dir=expand_path(paths.get("playlists_dir") or folders.PLAYLISTS),
        state_dir=expand_path(paths.get("state_dir") or folders.STATE),
        mpd_playlists_dir=expand_path(mpd_raw) if mpd_raw else None,
        audio_format=str(dl.get("format", "mp3")),
        bitrate=str(dl.get("bitrate", "320k")),
        link_mode=str(sync.get("link_mode", "hardlink")).lower(),
        generate_m3u=bool(sync.get("generate_m3u", True)),
        playlist_numbering=bool(sync.get("playlist_numbering", False)),
        raw=data,
    )


def plugins_enabled(data: dict[str, Any]) -> bool:
    """`[plugins] enabled` of a parsed config (default on). Raises `ValueError` when it says neither."""
    section = data.get("plugins", {})
    enabled = section.get("enabled", True) if isinstance(section, dict) else None
    if not isinstance(enabled, bool):
        raise ValueError("[plugins] enabled must be true or false")
    return enabled


def with_overrides(cfg: MusicConfig, overrides: dict[str, dict[str, Any]]) -> MusicConfig:
    """Return a copy of `cfg` with `{table: {key: value}}` overrides applied (e.g. from CLI flags)."""
    data = copy.deepcopy(cfg.raw)
    for table, values in overrides.items():
        data[table] = _table(data, table) | values
    return config_from_dict(data)
