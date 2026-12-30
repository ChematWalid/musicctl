"""
The environment that this command runs in, and a new one: they trade places in one step, and back if anything fails.

The new environment is made and tried beside the old one, in `STAGE`. Once it is in place it has a file, `MARK`, until
the GUI is in place too. Who starts Tarab and finds that file, while the program that does the update is gone, knows
that it was stopped in the middle, and brings both back (`repair`). So the command and the GUI always belong together.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from .. import __version__
from ..core.lock import brief_lock
from ..core.signals import on_stop
from ..errors import TarabError
from ..platform.files import read_bytes, remove, remove_tree, settle_folder, trade
from ..platform.processes import identity
from ..platform.reading import read_if_there
from ..platform.writing import atomic_write_bytes, atomic_write_text
from . import forward, gui
from .forward import Step
from .mark import MARK, environment, is_marked
from .memory import Attempt
from .receipt import NAMES, RECEIPT, Receipt, read

STAGE = ".musicctl-update"
"""Beside the environments of uv, so on the same file system. uv takes no name with a dot at its start for a tool."""
SCRIPTS = "scripts"
"""In `STAGE`: where uv puts the links to the commands of the new environment."""


def stage() -> Path:
    """Where the next version is made."""
    return environment().parent / STAGE


def source() -> Path:
    """The code of the release for a clone: to try it before the clone has it, and to know its files."""
    return stage() / "source"


def new_environment() -> Path:
    """It has the name of its package, as the present one had when it was installed; both can be another one now."""
    return next((it for name in NAMES if (it := stage() / name).is_dir()), stage() / environment().name)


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


@contextmanager
def no_stage_after_an_error() -> Iterator[None]:
    """It stays only when the present environment may still have to be taken back from there."""
    try:
        yield
    except BaseException:
        if not is_marked():
            remove_tree(stage(), ignore_errors=True)
        raise


def _names(places: dict[Path, Path]) -> dict[bytes, bytes]:
    """All forms in which a text can name each place, with what it becomes: uv also writes where links lead to."""
    names = {}
    for old, new in places.items():
        for one, other in ((old.resolve(), new.resolve()), (old, new)):
            names[os.fsencode(one)] = os.fsencode(other)
            names[one.as_uri().encode()] = other.as_uri().encode()
    return names


def written_for(folder: Path, places: dict[Path, Path]) -> None:
    """
    Let the texts in `folder` name the new places instead of the old ones: it was made elsewhere than it will be.

    Each is written as a new file, since uv may share the old one with its cache. Raises `TarabError` when a text
    or a link still names the stage afterwards, in whatever form.
    """
    names, in_stage = _names(places), f"/{STAGE}/".encode()
    old_name = re.compile(b"|".join(re.escape(it) for it in sorted(names, key=len, reverse=True)))
    for file in folder.rglob("*"):
        if file.is_symlink():
            after = os.fsencode(file.readlink())
        elif not file.is_file() or b"\0" in (before := read_bytes(file)):
            continue
        else:
            after = old_name.sub(lambda found: names[found[0]], before)
            if after != before:
                atomic_write_bytes(file, after, file.stat().st_mode & 0o7777)
        if in_stage in after:
            raise TarabError(f"uv wrote something unknown into {file.name}. Nothing was changed.")


def _settle(*paths: Path) -> None:
    """Write files and folders to their drive, so that a power cut cannot leave names without what belongs to them."""
    for path in paths:
        if not path.is_symlink():
            settle_folder(path)


def settle_new_environment() -> None:
    """All of it is on the drive before it takes the place of the present one."""
    _settle(*new_environment().rglob("*"), new_environment())


def trade_places(one: Path, other: Path) -> None:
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


@dataclass(frozen=True)
class Left(Attempt):
    """An update whose environment is in place. `step` is that of the clone, if it is one."""

    step: Step | None = None


@contextmanager
def swapped(version: str, step: Step | None = None) -> Iterator[None]:
    """
    Inside, the new environment is in place. At the end it stays; after an error all is as before, also the clone.

    A signal does not end this program meanwhile: what remains to do takes a moment.
    """
    with on_stop(lambda: None):
        gui.save(stage())
        left = Left(version, identity(os.getpid()), step)
        atomic_write_text(new_environment() / MARK, json.dumps(asdict(left)))
        trade_places(new_environment(), environment())
        try:
            _add_scripts()
            yield
        except BaseException:
            _undo(step)
            raise
        _finish()


def _undo(step: Step | None) -> None:
    if step:
        forward.go_back(step, source())
    gui.put_back(stage())
    new = read(environment())
    trade_places(new_environment(), environment())
    for link, program in _scripts(new):
        if link.is_symlink() and not link.exists() and link.readlink() == program:
            remove(link)
    remove_tree(stage(), ignore_errors=True)


def _scripts(receipt: Receipt | None) -> list[tuple[Path, Path]]:
    """The links to the commands of a receipt, and where each leads."""
    names = receipt.scripts.items() if receipt else ()
    return [(link, environment() / "bin" / name) for name, link in names]


def _add_scripts() -> None:
    """The links to the old commands lead to the new ones; one that is new has none yet, or one that leads nowhere."""
    for link, program in _scripts(read(environment())):
        if not link.exists():
            remove(link, missing_ok=True)
            link.symlink_to(program)


def _finish() -> None:
    _settle(environment().parent, *(it for file in gui.files() for it in (file, file.parent)))
    remove(environment() / MARK)
    remove_tree(stage(), ignore_errors=True)


def _left() -> Left | None:
    """The update that put this environment in place and did not finish (None: there is none)."""
    text = read_if_there(environment() / MARK)
    if not text:
        return None
    row = json.loads(text)
    return Left(row["version"], row["process"], Step(**row["step"]) if row.get("step") else None)


def _is_done(left: Left) -> bool:
    is_new = forward.is_done(left.step) if left.step else __version__ == left.version
    return is_new and gui.is_version(left.version)


def repair() -> bool:
    """
    Finish or undo an update that was stopped in the middle. Returns whether this program has to begin again.

    Raises:
        OSError, TarabError: If that does not work.
    """
    left = _left()
    if left is None or left.goes_on:
        return False
    with on_stop(lambda: None), brief_lock(environment() / RECEIPT):
        if _left() is not None:
            if _is_done(left):
                _add_scripts()
                _finish()
            else:
                _undo(left.step)
    return True
