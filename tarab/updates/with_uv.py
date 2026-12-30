"""A Tarab that uv installed from the wheel of a release: the environment for the next one, and its place."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..errors import TarabError
from . import gui, swap
from .mark import environment
from .programs import needed, run
from .receipt import NAMES, Receipt, options, read
from .release import Release

WHEEL = "{}-{}-py3-none-any.whl"


def wheel(release: Release) -> str:
    """The one of `release`, whatever its package is called."""
    names = [WHEEL.format(name, release.version) for name in NAMES]
    return next((name for name in names if name in release.files), names[-1])


def receipt() -> Receipt:
    """That of this installation. Raises `TarabError` when it is gone."""
    if found := read(environment()):
        return found
    raise TarabError("uv does not know this Tarab any more. Nothing was changed.")


def lasting_problem() -> str:
    """Why this installation cannot be updated, whatever the next version is ("" when it can)."""
    if unknown := receipt().unknown:
        return (
            f"Tarab was installed with more options of uv ({', '.join(unknown)}), which would be lost: "
            "update it in a terminal, the way it was installed."
        )
    return ""


def make_environment(itself: Path, version: str, more: dict[Path, Path]) -> None:
    """
    Install the wheel or clone `itself` beside this Tarab, as this one was installed, and try it.

    Args:
        more: Places that the new environment names, and what they will be.

    Raises:
        TarabError: If it cannot be installed or is not `version`. Nothing is in place yet.
    """
    now = receipt()
    scripts = swap.stage() / swap.SCRIPTS
    places = {"UV_TOOL_DIR": str(swap.stage()), "UV_TOOL_BIN_DIR": str(scripts)}
    install = [needed("uv"), "tool", "install", "--force", *options(now, itself)]
    run(install, f"uv could not install Tarab {version}", places, swap.stage())
    new = swap.new_environment()
    said = run([new / "bin/tarab", "--version"], f"Tarab {version} does not start")
    if said.strip() != f"tarab {version}" or read(new) is None:
        raise TarabError(f"What uv made is not Tarab {version}. Nothing was changed.")
    swap.written_for(new, {new: environment(), scripts: now.command.parent, **more})
    swap.settle_new_environment()


def prepare(folder: Path, version: str) -> None:
    """Make and try all of the new version, from the files in `folder`. Raises `TarabError`."""
    with swap.new_stage():
        unpack_gui(folder, version)
        wheels = (folder / WHEEL.format(name, version) for name in NAMES)
        make_environment(next(it for it in wheels if it.is_file()), version, {})


def unpack_gui(folder: Path, version: str) -> None:
    """Have the GUI of `folder` in the stage, if one is installed. Raises `TarabError`."""
    for archive in gui.archives(version):
        gui.unpack(folder / archive, swap.stage(), version)


def put_gui(version: str) -> None:
    """The GUI of `unpack_gui` takes the place of the installed one. Raises `TarabError`."""
    for archive in gui.archives(version):
        gui.put(swap.stage() / archive.removesuffix(".tar.gz"))
        if not gui.is_version(version):
            raise TarabError(f"The GUI is not {version} after it was installed.")


def starts_as(version: str) -> None:
    """Raises `TarabError` when the installed command does not start, or is not `version`."""
    said = run([receipt().command, "--version"], "The new Tarab does not start").strip()
    if said != f"tarab {version}":
        raise TarabError(f"The command is not Tarab {version} after it was installed.")


def put(folder: Path, version: str, open_gui: Sequence[str]) -> str:
    """The command and the GUI take their places. Raises `TarabError`; then both are as before."""
    with swap.swapped(version):
        put_gui(version)
        starts_as(version)
    return ""
