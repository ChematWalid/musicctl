"""Getting a new version and putting it in place, one at a time."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from .. import __version__
from ..core.config import MusicConfig, resolve_config_path
from ..core.lock import DOWNLOADS_FILENAME, LibraryBusyError, library_lock
from ..core.progress import StepProgress
from ..errors import MusicctlError
from ..platform.processes import identity, start_apart
from ..platform.release import gui
from ..services import timers
from . import files, memory, swap
from .idle import gui_is_open, what_runs
from .kinds import Kind, present
from .looking import is_new, why_not
from .memory import Attempt, Known
from .release import Release

log = logging.getLogger("musicctl")

LOCK_FILENAME = "update.lock"
LONGEST_END = 180.0
"""Seconds. The GUI waits up to 40 for its server, which may finish a change."""
LOOK_SECONDS = 0.1


ANOTHER = "The installer of a new version still runs. Look again when it is done."


def another_goes_on(cfg: MusicConfig) -> bool:
    """Whether another program puts a new version in place, such as the installer of Windows."""
    attempt = memory.load(cfg.state_dir).attempt
    return attempt is not None and attempt.goes_on and attempt.process != identity(os.getpid())


def _new(kind: Kind, known: Known) -> Release:
    """The version to install. Raises `MusicctlError` when there is none, or it cannot be installed."""
    if known.release is None or not is_new(known):
        raise MusicctlError(f"There is no newer version than musicctl {__version__}.")
    if why := why_not(kind, known):
        raise MusicctlError(why)
    return known.release


def get(cfg: MusicConfig, known: Known, progress: StepProgress) -> None:
    """Have the files of the newest version here, checked. Raises `MusicctlError`."""
    kind = present()
    new = _new(kind, known)
    with library_lock(cfg.state_dir, timeout=0, filename=LOCK_FILENAME):
        files.get(cfg.state_dir, new, kind.files(new.version), progress)


def refuse_if_busy(cfg: MusicConfig, kind: Kind) -> None:
    """Raises `LibraryBusyError`, which says what has to end first."""
    if runs := what_runs(cfg):
        raise LibraryBusyError(f"musicctl is busy: {runs}. Update it when that is done.")
    if gui_is_open() and not kind.gui_may_be_open:
        raise LibraryBusyError("The GUI is open: update there, or close it first.")


def install(cfg: MusicConfig, known: Known, progress: StepProgress, open_gui: Sequence[str] = ()) -> bool:
    """
    Put the newest version in place. Returns whether that is done; else the installer goes on with it.

    Args:
        open_gui: The command with which the installer opens the GUI at its end, if it does.

    Raises:
        MusicctlError: If it does not work. Then the command and the GUI are as before.
    """
    kind = present()
    alone = library_lock(cfg.state_dir, timeout=0, filename=LOCK_FILENAME)
    with alone, remembered(cfg), swap.no_stage_after_an_error():
        if another_goes_on(cfg):
            raise LibraryBusyError(ANOTHER)
        new = _new(kind, known)
        refuse_if_busy(cfg, kind)
        folder = files.get(cfg.state_dir, new, kind.files(new.version), progress)
        log.info("Preparing musicctl %s...", new.version)
        _note(cfg, Attempt(new.version, identity(os.getpid())))
        kind.prepare(folder, new.version)
        refuse_if_busy(cfg, kind)
        with _nothing_changes(cfg):
            goes_on = kind.put(folder, new.version, open_gui)
        _note(cfg, Attempt(new.version, goes_on) if goes_on else None)
    if goes_on:
        return False
    files.forget_others(cfg.state_dir, new.version)
    _restart_services(cfg)
    return True


@contextmanager
def _nothing_changes(cfg: MusicConfig) -> Iterator[None]:
    """No other musicctl downloads or changes the library meanwhile. Raises `LibraryBusyError` when one does."""
    downloads = library_lock(cfg.state_dir, timeout=0, filename=DOWNLOADS_FILENAME)
    with downloads, library_lock(cfg.state_dir, timeout=0):
        yield


def _note(cfg: MusicConfig, attempt: Attempt | None) -> None:
    memory.change(cfg.state_dir, lambda known: replace(known, attempt=attempt, failed=""))


@contextmanager
def remembered(cfg: MusicConfig) -> Iterator[None]:
    """Why the update inside did not work is told by the next GUI too, unless another one still goes on."""
    try:
        yield
    except BaseException as exc:
        why = str(exc) or "The update was stopped before it was done."
        if another_goes_on(cfg):
            raise
        memory.change(cfg.state_dir, lambda known: replace(known, attempt=None, failed=why))
        raise


def _restart_services(cfg: MusicConfig) -> None:
    """The new version is in place, so a service that does not start again is no failure of the update."""
    try:
        for name in timers.restart_steady(cfg):
            log.info("Started again: %s", name)
    except MusicctlError as exc:
        log.warning(
            "What musicctl runs all the time is still the version before, until you log in again: %s", exc
        )


def wait_for_end(pid: int) -> None:
    """Wait until the process `pid` has ended. Raises `MusicctlError` when it does not."""
    process, deadline = identity(pid), time.monotonic() + LONGEST_END
    while process and identity(pid) == process:
        if time.monotonic() > deadline:
            raise MusicctlError("The GUI did not close, so nothing was changed. Close it and try again.")
        time.sleep(LOOK_SECONDS)


def gui_command(config: Path | None) -> list[str]:
    """What opens the GUI with the config that this command was given, as another one means another library."""
    return [str(gui()), *(["--config", str(resolve_config_path(config))] if config else [])]


def open_the_gui(command: Sequence[str]) -> None:
    """Open the GUI, unless it is open or there is none."""
    if gui().is_file() and not gui_is_open():
        start_apart(list(command), Path.home())
