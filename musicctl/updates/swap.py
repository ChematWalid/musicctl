"""
The environment that this command runs in, and a new one: they trade places in one step, and back if anything fails.

The new environment is made and tried beside the old one, in `STAGE`. Once it is in place it has a file, `MARK`, until
the GUI is in place too. Who starts musicctl and finds that file, while the program that does the update is gone, knows
that it was stopped in the middle, and brings both back (`repair`). So the command and the GUI always belong together.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .. import __version__
from ..core.lock import brief_lock
from ..core.signals import on_stop
from ..errors import MusicctlError
from ..platform.files import read_bytes, remove, remove_tree, settle_folder, trade
from ..platform.processes import identity
from ..platform.reading import read_if_there
from ..platform.writing import atomic_write_bytes, atomic_write_text
from . import gui
from .memory import Attempt
from .receipt import RECEIPT, Receipt, read

STAGE = ".musicctl-update"
"""Beside the environments of uv, so on the same file system. uv takes no name with a dot at its start for a tool."""
SCRIPTS = "scripts"
"""In `STAGE`: where uv puts the links to the commands of the new environment."""
MARK = "musicctl-update.json"


def environment() -> Path:
    """The folder that this Python runs in."""
    return Path(sys.prefix)


def stage() -> Path:
    """Where the next version is made."""
    return environment().parent / STAGE


def new_environment() -> Path:
    """It has the same name as the present one, that of the tool."""
    return stage() / environment().name


@contextmanager
def new_stage() -> Iterator[None]:
    """Begin with an empty stage, whatever an earlier update left. An error inside leaves none."""
    if stage().exists():
        remove_tree(stage())
    stage().mkdir()
    try:
        yield
    except BaseException:
        remove_tree(stage(), ignore_errors=True)
        raise


def written_for(folder: Path, places: dict[Path, Path]) -> None:
    """
    Let the texts in `folder` name the new places instead of the old ones: it was made elsewhere than it will be.

    Each is written as a new file, since uv may share the old one with its cache. Raises `MusicctlError` when a text
    still names the stage afterwards.
    """
    names = [(os.fsencode(old), os.fsencode(new)) for old, new in places.items()]
    names += [(old.as_uri().encode(), new.as_uri().encode()) for old, new in places.items()]
    for file in folder.rglob("*"):
        if file.is_symlink() or not file.is_file():
            continue
        before = after = read_bytes(file)
        if b"\0" in before:
            continue
        for old, new in names:
            after = after.replace(old, new)
        if os.fsencode(stage()) in after:
            raise MusicctlError(f"uv wrote something unknown into {file.name}. Nothing was changed.")
        if after != before:
            atomic_write_bytes(file, after, file.stat().st_mode & 0o7777)


def _settle(*paths: Path) -> None:
    """Write files and folders to their drive, so that a power cut cannot leave names without what belongs to them."""
    for path in paths:
        if not path.is_symlink():
            settle_folder(path)


def settle_new_environment() -> None:
    """All of it is on the drive before it takes the place of the present one."""
    _settle(*new_environment().rglob("*"), new_environment())


def _trade_places(one: Path, other: Path) -> None:
    """
    Where the system has no single step for it, there are three.

    shortcut: only a power cut between them could leave no command; that needs a file system without `trade`.
    """
    if trade(one, other):
        return
    aside = one.with_name(f"{one.name}.aside")
    one.rename(aside)
    try:
        other.rename(one)
    except OSError:
        aside.rename(one)
        raise
    aside.rename(other)


@contextmanager
def swapped(version: str) -> Iterator[None]:
    """
    Inside, the new environment is in place. At the end it stays; after an error, that and the GUI are as before.

    A signal does not end this program meanwhile: what remains to do takes a moment.
    """
    with on_stop(lambda: None):
        gui.save(stage())
        mark = {"version": version, "process": identity(os.getpid())}
        atomic_write_text(new_environment() / MARK, json.dumps(mark))
        _trade_places(new_environment(), environment())
        try:
            yield
        except BaseException:
            _undo()
            raise
        _finish()


def _undo() -> None:
    gui.put_back(stage())
    _trade_places(new_environment(), environment())
    remove_tree(stage(), ignore_errors=True)


def _add_scripts(new: Receipt) -> None:
    """The links to the old commands lead to the new ones; one that is new has none yet."""
    for name, link in new.scripts.items():
        if not link.exists():
            link.symlink_to(environment() / "bin" / name)


def _finish() -> None:
    if new := read(environment()):
        _add_scripts(new)
    _settle(environment().parent, *(it for file in gui.files() for it in (file, file.parent)))
    remove(environment() / MARK)
    remove_tree(stage(), ignore_errors=True)


def _left() -> Attempt | None:
    """The update that put this environment in place and did not finish (None: there is none)."""
    text = read_if_there(environment() / MARK)
    return Attempt(**json.loads(text)) if text else None


def repair() -> bool:
    """
    Finish or undo an update that was stopped in the middle. Returns whether this program has to begin again.

    Raises:
        OSError, MusicctlError: If that does not work.
    """
    left = _left()
    if left is None or left.goes_on:
        return False
    with brief_lock(environment() / RECEIPT):
        if _left() is not None:
            if __version__ == left.version and gui.is_version(left.version):
                _finish()
            else:
                _undo()
    return True
