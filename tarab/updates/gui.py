"""The GUI of Linux: trying the one of a release, putting it in place, and putting the one before back."""

from __future__ import annotations

import logging
import shutil
import tarfile
from functools import lru_cache
from pathlib import Path

from ..errors import TarabError
from ..platform.files import replace, settle_folder
from ..platform.release import GUI_ARCHIVE, gui
from .programs import needed, run
from .versions import is_version as is_a_version

log = logging.getLogger("tarab")

MOST_UNPACKED = 1024 * 1024 * 1024
SAVED = "tarab-gui.before"
LONGEST_ANSWER = 10.0
"""Seconds for a GUI to say its version."""


def archives(version: str) -> list[str]:
    """The file of a release with the GUI; none when no GUI is installed."""
    return [GUI_ARCHIVE.format(version)] if files() else []


def files() -> list[Path]:
    """The installed GUI; none when there is none."""
    return [gui()] if gui().is_file() else []


def _version_of(program: Path) -> str:
    said = run([program, "--version"], "The GUI does not start", longest=LONGEST_ANSWER).split()
    return said[-1] if said else ""


def version() -> str:
    """That of the installed GUI ("": there is none, or it does not say)."""
    program = gui()
    if not program.is_file():
        return ""
    about = program.stat()
    return _said_by(program, about.st_ino, about.st_mtime_ns)


@lru_cache(maxsize=1)
def _said_by(program: Path, _file: int, _changed: int) -> str:
    """The same file is started only once to ask it."""
    try:
        said = _version_of(program)
    except TarabError as exc:
        log.debug("The version of the GUI is not known: %s", exc)
        return ""
    return said if is_a_version(said) else ""


def is_version(version: str) -> bool:
    """Whether the installed GUI is `version`, or there is none."""
    return not gui().is_file() or _version_of(gui()) == version


def unpack(archive: Path, target: Path, version: str) -> Path:
    """
    The folder with the GUI of `archive`, unpacked into `target` and tried: it has to run here, and be `version`.

    Raises `TarabError`. The filter refuses what would leave `target`.
    """
    try:
        with tarfile.open(archive) as packed:
            if sum(member.size for member in packed.getmembers()) > MOST_UNPACKED:
                raise tarfile.TarError("it is too large")
            packed.extractall(target, filter="data")
    except (tarfile.TarError, EOFError) as exc:
        raise TarabError(f"{archive.name} cannot be unpacked: {exc}. Nothing was changed.") from exc
    folder = target / archive.name.removesuffix(".tar.gz")
    if (found := _version_of(folder / "tarab-gui")) != version:
        raise TarabError(f"{archive.name} has the GUI {found}, not {version}. Nothing was changed.")
    return folder


def _copy(program: Path, target: Path) -> None:
    """`target` is replaced in one step: one that is open goes on with its own file."""
    new = target.with_name(f"{target.name}.new")
    shutil.copy2(program, new)
    replace(new, target)


def save(stage: Path) -> None:
    """Keep the GUI that is installed in `stage`."""
    if gui().is_file():
        _copy(gui(), stage / SAVED)


def put(unpacked: Path, version: str) -> None:
    """Install the GUI of `unpack`, which has to be `version` then. Raises `TarabError`."""
    run([needed("sh"), unpacked / "install.sh"], "The GUI could not be installed", folder=unpacked)
    if not is_version(version):
        raise TarabError(f"The GUI is not {version} after it was installed.")


def settle() -> None:
    """The installed GUI is on the drive, whatever happens to the computer."""
    for file in files():
        settle_folder(file)
        settle_folder(file.parent)


def put_back(stage: Path) -> None:
    """The one that `save` kept takes its place again."""
    if (stage / SAVED).is_file():
        _copy(stage / SAVED, gui())
