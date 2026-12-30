"""The GUI of Linux: trying the one of a release, putting it in place, and putting the one before back."""

from __future__ import annotations

import shutil
import tarfile
from pathlib import Path

from ..errors import MusicctlError
from ..platform.files import replace
from ..platform.release import GUI_ARCHIVE, gui
from .programs import needed, run

MOST_UNPACKED = 1024 * 1024 * 1024
SAVED = "musicctl-gui.before"


def archives(version: str) -> list[str]:
    """The file of a release with the GUI; none when no GUI is installed."""
    return [GUI_ARCHIVE.format(version)] if files() else []


def files() -> list[Path]:
    """The installed GUI; none when there is none."""
    return [gui()] if gui().is_file() else []


def _version_of(program: Path) -> str:
    return run([program, "--version"], "The GUI does not start").strip().removeprefix("musicctl-gui ")


def is_version(version: str) -> bool:
    """Whether the installed GUI is `version`, or there is none."""
    return not gui().is_file() or _version_of(gui()) == version


def unpack(archive: Path, target: Path, version: str) -> Path:
    """
    The folder with the GUI of `archive`, unpacked into `target` and tried: it has to run here, and be `version`.

    Raises `MusicctlError`. The filter refuses what would leave `target`.
    """
    try:
        with tarfile.open(archive) as packed:
            if sum(member.size for member in packed.getmembers()) > MOST_UNPACKED:
                raise tarfile.TarError("it is too large")
            packed.extractall(target, filter="data")
    except (tarfile.TarError, EOFError) as exc:
        raise MusicctlError(f"{archive.name} cannot be unpacked: {exc}. Nothing was changed.") from exc
    folder = target / archive.name.removesuffix(".tar.gz")
    if (found := _version_of(folder / "musicctl-gui")) != version:
        raise MusicctlError(f"{archive.name} has the GUI {found}, not {version}. Nothing was changed.")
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


def put(unpacked: Path) -> None:
    """Install the GUI of `unpack`. Raises `MusicctlError`."""
    run([needed("sh"), unpacked / "install.sh"], "The GUI could not be installed", folder=unpacked)


def put_back(stage: Path) -> None:
    """The one that `save` kept takes its place again."""
    if (stage / SAVED).is_file():
        _copy(stage / SAVED, gui())
