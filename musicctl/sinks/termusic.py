"""termusic: reads `.m3u8` files from its `music_dirs`; this sink checks that the library is covered."""

from __future__ import annotations

import logging
import tomllib
from pathlib import Path

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..errors import UnreadableError
from ..platform.reading import read_text
from .base import SINKS, options

log = logging.getLogger("musicctl")

DEFAULT_CONFIG = "~/.config/termusic/server.toml"


def music_dirs(config_path: Path) -> list[Path]:
    """`music_dirs` from termusic's server.toml (empty if unreadable)."""
    try:
        data = tomllib.loads(read_text(config_path))
    except (OSError, UnreadableError, tomllib.TOMLDecodeError) as exc:
        log.warning("Cannot read termusic config %s: %s", config_path, exc)
        return []
    dirs = data.get("music_dirs") or data.get("player", {}).get("music_dirs") or []
    return [Path(str(d)).expanduser().resolve() for d in dirs]


class TermusicSink:
    """No files of its own; warns when termusic cannot see the playlists folder."""

    name = "termusic"
    description = "termusic (reads the .m3u8 files from its music_dirs)"

    def _config(self, cfg: MusicConfig) -> Path:
        return Path(str(options(cfg, "termusic").get("config", DEFAULT_CONFIG))).expanduser()

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """On when termusic is configured."""
        return self._config(cfg).is_file()

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Nothing to write: the canonical `.m3u8` is what termusic reads."""

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """True when a termusic music dir contains the playlists folder."""
        target = cfg.playlists_dir.resolve()
        covered = any(target == d or d in target.parents for d in music_dirs(self._config(cfg)))
        if not covered:
            log.warning("termusic's music_dirs do not include %s; add it to %s", target, self._config(cfg))
        return covered

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Nothing to delete."""


SINKS.register("termusic", TermusicSink())
