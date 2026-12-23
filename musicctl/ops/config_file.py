"""Changes to the config file, which stays as the user wrote it otherwise."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from ..app import open_app
from ..core.config import MusicConfig, config_from_dict
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..errors import MusicctlError
from ..platform.files import read_bytes

LOCK_SECONDS = 10.0


def rewrite(
    cfg: MusicConfig,
    path: Path,
    change: Callable[[str], str],
    dry_run: bool = False,
    timeout: float = LOCK_SECONDS,
) -> MusicConfig:
    """
    Replace the text of the config file at `path` with `change(text)` and return the new config.

    Nothing is written in a dry run, or when the result does not load. A symlink and the file's mode stay.
    """
    with library_lock(cfg.state_dir, timeout=timeout, filename="config.lock"):
        try:
            old = read_bytes(path).decode()  # with the ends of its lines
        except FileNotFoundError:
            old = ""
        new = change(old)
        changed = config_from_dict(tomllib.loads(new))
        open_app(changed)
        if not dry_run:
            target = path.resolve()  # a symlinked config stays a symlink
            try:
                mode = target.stat().st_mode & 0o7777 if target.is_file() else None
                atomic_write_text(target, new, mode)
            except OSError as exc:
                raise MusicctlError(f"Cannot write {target}: {exc}") from exc
    return replace(changed, path=path)
