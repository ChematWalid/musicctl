"""Changes to the themes of the user, and which one is on. The last one can be taken back."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import wraps
from pathlib import Path
from typing import Any, Concatenate

from ..core.config import MusicConfig, load_config
from ..core.fsutil import atomic_write_bytes, atomic_write_text
from ..core.lock import library_lock
from ..core.toml import set_key
from ..errors import UnusableFileError, UsageError
from ..ops.config_file import rewrite
from ..platform.files import remove
from ..platform.reading import read_json_if_there
from .file import read
from .store import folder, settings, stamp

LAST = ".themes_before.json"
"""In the folder of the state: hidden, so that no backup has it."""
LOCK = "themes.lock"
BYTES = "latin-1"
"""Any file can be kept as a text in this, also a damaged one."""

type Chosen = Mapping[str, Any]
"""Settings of the group `gui` by their name."""


@dataclass(frozen=True)
class Place:
    """Where changes are made, and how."""

    cfg: MusicConfig
    dry_run: bool = False
    timeout: float = 10.0


@contextmanager
def _alone(place: Place) -> Iterator[Place]:
    """Keep the themes from others, and give the place with the settings as they are now."""
    if place.dry_run:
        yield place
        return
    with library_lock(place.cfg.state_dir, timeout=place.timeout, filename=LOCK):
        yield replace(place, cfg=load_config(settings(place.cfg), must_exist=False))


def changing[**P, T](work: Callable[Concatenate[Place, P], T]) -> Callable[Concatenate[Place, P], T]:
    """Make `work` look at the themes and change them without anybody in between. It cannot call another such one."""

    @wraps(work)
    def alone(place: Place, /, *args: P.args, **kwargs: P.kwargs) -> T:
        with _alone(place) as now:
            return work(now, *args, **kwargs)

    return alone


def _kept(path: Path) -> str | None:
    """What is in the file, None without one of exactly this name, also where the disk ignores capitals."""
    there = path.parent.iterdir() if path.parent.is_dir() else ()
    if path.name not in {file.name for file in there}:
        return None
    try:
        return read(path.resolve()).decode(BYTES)
    except ValueError as exc:
        raise UnusableFileError(f"{path.name} is no theme: {exc}. Remove it yourself.", path.parent) from exc


def _choose(place: Place, chosen: Chosen) -> None:
    """Write settings of the group `gui`; None for one that goes."""

    def change(text: str) -> str:
        for name, value in chosen.items():
            text = set_key(text, ("gui", name), value)
        return text

    if any(value is not None or name in place.cfg.section("gui") for name, value in chosen.items()):
        rewrite(place.cfg, settings(place.cfg), change, timeout=place.timeout)


def _write(files: Mapping[str, str | None], place: Place, chosen: Chosen) -> None:
    """
    New files come first and old ones go last, so that the theme that is on is there all the time.

    One that only gets other capitals goes first: on some disks both names are the same file. So no path is a key
    here: those of Windows are equal then.
    """
    there = folder(place.cfg)
    new = {name.casefold() for name, text in files.items() if text is not None}
    old = [name for name, text in files.items() if text is None]
    for name in old:
        if name.casefold() in new:
            remove(there / name, missing_ok=True)
    for name, text in files.items():
        if text is not None:
            atomic_write_bytes((there / name).resolve(), text.encode(BYTES), lasting=True)
    _choose(place, chosen)
    for name in old:
        if name.casefold() not in new:
            remove(there / name, missing_ok=True)


def apply(
    place: Place,
    files: Mapping[str, str | None],
    chosen: Chosen | None = None,
    was: str = "",
) -> None:
    """
    Make `files` of the folder of themes be so, and remember how it was. Only for what is `changing`.

    Args:
        files: The contents by name, None for a file that goes.
        chosen: The settings that change with them, such as which theme is on.
        was: The `stamp` that the files must have still.

    Raises:
        UsageError: If a file is another one than `was` says.
    """
    if place.dry_run:
        return
    before = {name: _kept(folder(place.cfg) / name) for name in files}
    for name, text in before.items():
        if was and text is not None and stamp(text.encode(BYTES)) != was:
            raise UsageError(
                f"{name} was changed by something else since you opened it. Nothing was saved: "
                "save yours under another name, or open it again."
            )
    now = place.cfg.section("gui")
    record = {"files": before, "chosen": {name: now.get(name) for name in chosen or {}}}
    try:
        atomic_write_text(place.cfg.state_dir / LAST, json.dumps(record))
        _write(files, place, chosen or {})
    except OSError as exc:
        raise UnusableFileError(f"Cannot write the theme: {exc}", folder(place.cfg)) from exc


@changing
def undo(place: Place) -> None:
    """
    Make the themes what they were before the last change; a second time does it again.

    Raises:
        UsageError: If nothing was changed yet.
    """
    record = read_json_if_there(place.cfg.state_dir / LAST, None)
    if not record:
        raise UsageError("No theme was changed yet.")
    apply(place, record["files"], record["chosen"])
