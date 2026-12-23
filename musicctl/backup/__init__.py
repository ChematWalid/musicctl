"""
Portable backups: one zip with playlists, pins, state, lyrics files, config and optionally audio.

Layout: `backup.json` (format, date, size and time of every file), `config.toml`,
`playlists/<name>.m3u8` (entries written as `../tracks/<file>`), `state/*.json` and
`tracks/<file>`. Secrets and rebuildable caches are never included.

A restore checks the whole archive before it changes anything, and merges: playlists, pins and
audio that exist only on this machine stay.
"""

from .archive import Contents
from .config import scrub_config
from .create import create_backup
from .restore import RestoreReport, apply_restore, plan_restore

__all__ = ["Contents", "RestoreReport", "apply_restore", "create_backup", "plan_restore", "scrub_config"]
