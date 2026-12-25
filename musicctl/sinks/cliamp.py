"""cliamp: re-import each changed `.m3u8` (cliamp stores its own TOML copy)."""

from __future__ import annotations

import logging
import subprocess

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..platform.programs import find_program
from .base import SINKS

log = logging.getLogger("musicctl")


class CliampSink:
    """Keeps cliamp's playlists in step via `cliamp playlist delete/import`."""

    name = "cliamp"
    description = "cliamp playlists (re-imported from the .m3u8 files)"

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Always on by default; refresh is a no-op when cliamp is not installed."""
        return True

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """No file of its own: cliamp imports the canonical `.m3u8` at refresh time."""

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the playlist from cliamp. cliamp may never have had it."""
        cliamp_bin = find_program("cliamp")
        if cliamp_bin and not dry_run:
            proc = subprocess.run(
                [cliamp_bin, "playlist", "delete", "--", playlist],
                capture_output=True,
                encoding="utf-8",
                check=False,
            )
            if proc.returncode != 0 and "no such file" not in proc.stderr:
                log.warning("cliamp delete failed for %s: %s", playlist, proc.stderr.strip())

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Delete and re-import each playlist in cliamp. False if cliamp is missing or any import fails."""
        cliamp_bin = find_program("cliamp")
        if dry_run or not cliamp_bin:
            return False
        ok = True
        for name in playlists:
            m3u8 = cfg.playlists_dir / f"{name}.m3u8"
            if not m3u8.is_file():
                continue
            subprocess.run([cliamp_bin, "playlist", "delete", "--", name], capture_output=True, check=False)
            proc = subprocess.run(
                [cliamp_bin, "playlist", "import", str(m3u8)],
                capture_output=True,
                encoding="utf-8",
                check=False,
            )
            if proc.returncode != 0:
                ok = False
                log.warning("cliamp import failed for %s: %s", name, proc.stderr.strip())
        return ok


SINKS.register("cliamp", CliampSink())
