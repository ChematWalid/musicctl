"""Changes to the config file, which stays as the user wrote it otherwise."""

from __future__ import annotations

import logging
import stat
import tomllib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from ..app import open_app
from ..core.config import MARK, MusicConfig, config_from_dict, kept_copy, load_config
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..core.stamps import new_stamp
from ..errors import BrokenConfigError, TarabError, UnusableFileError, UsageError
from ..platform.files import read_bytes
from ..platform.writing import atomic_write_bytes

log = logging.getLogger("tarab")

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

    Nothing is written in a dry run, or when the result does not load. A symlink and the file's mode stay. So
    do the ends of its lines, and the mark at its start if it has one.
    """
    with library_lock(cfg.state_dir, timeout=timeout, filename="config.lock"):
        try:
            old = read_bytes(path).decode()
        except FileNotFoundError:
            old = ""
        mark = MARK if old.startswith(MARK) else ""
        new = change(old.removeprefix(MARK))
        changed = config_from_dict(tomllib.loads(new))
        _ = open_app(changed).sinks
        if not dry_run:
            target = path.resolve()
            try:
                mode = target.stat().st_mode & 0o7777 if target.is_file() else None
                atomic_write_text(target, mark + new, mode, lasting=True)
            except OSError as exc:
                raise UnusableFileError(f"Cannot write {target}: {exc}", target.parent) from exc
    return replace(changed, path=path)


def remember(cfg: MusicConfig) -> None:
    """Keep the text of the config file, which could be read, for the time when it cannot. Only when it changed."""
    if cfg.path is None or not cfg.path.is_file():
        return
    copy = kept_copy(cfg.path)
    try:
        text, mode = read_bytes(cfg.path), _mode(cfg.path)
        if copy.is_file() and _mode(copy) == mode and read_bytes(copy) == text:
            return
        if config_from_dict(tomllib.loads(text.decode().removeprefix(MARK))).raw == cfg.raw:
            atomic_write_bytes(copy, text, mode, lasting=True)
    except (OSError, TarabError, ValueError) as exc:
        log.debug("The settings are not kept: %s", exc)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def last_good(path: Path) -> MusicConfig:
    """What the config file `path` said when it could be read; the defaults when that is not known."""
    try:
        return replace(load_config(kept_copy(path), must_exist=False), path=path)
    except TarabError:
        return replace(config_from_dict({}), path=path)


def restore(path: Path, dry_run: bool = False) -> Path:
    """
    Put the last text that could be read in the place of a config file that cannot be read.

    Returns:
        Where the broken file is now.

    Raises:
        UsageError: If the config file can be read.
        TarabError: If no good text is kept, or nothing can be written.
    """
    try:
        load_config(path, must_exist=False)
    except BrokenConfigError as exc:
        broken = exc
    else:
        raise UsageError(f"The settings in {path} can be read: there is no need to go back.")
    if not (copy := kept_copy(path)).is_file():
        raise TarabError(f"{broken} No earlier settings are known.")
    load_config(copy)
    target = path.resolve()
    aside = target.with_name(f"{target.stem}.broken-{new_stamp(())}{target.suffix}")
    if not dry_run:
        try:
            atomic_write_bytes(aside, read_bytes(target), _mode(target), lasting=True)
            atomic_write_bytes(target, read_bytes(copy), _mode(target), lasting=True)
        except OSError as exc:
            raise UnusableFileError(f"Cannot write {target}: {exc}", target.parent) from exc
    return aside
