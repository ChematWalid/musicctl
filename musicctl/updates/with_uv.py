"""A musicctl that uv installed from the wheel of a release: the environment for the next one, and its place."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ..errors import MusicctlError
from . import gui, swap
from .mark import environment
from .programs import needed, run
from .receipt import Receipt, options, read

WHEEL = "musicctl-{}-py3-none-any.whl"


def receipt() -> Receipt:
    """That of this installation. Raises `MusicctlError` when it is gone."""
    if found := read(environment()):
        return found
    raise MusicctlError("uv does not know this musicctl any more. Nothing was changed.")


def lasting_problem() -> str:
    """Why this installation cannot be updated, whatever the next version is ("" when it can)."""
    if unknown := receipt().unknown:
        return (
            f"musicctl was installed with more options of uv ({', '.join(unknown)}), which would be lost: "
            "update it in a terminal, the way it was installed."
        )
    return ""


def make_environment(itself: Path, version: str, more: dict[Path, Path]) -> None:
    """
    Install the wheel or clone `itself` beside this musicctl, as this one was installed, and try it.

    Args:
        more: Places that the new environment names, and what they will be.

    Raises:
        MusicctlError: If it cannot be installed or is not `version`. Nothing is in place yet.
    """
    now, new = receipt(), swap.new_environment()
    scripts = swap.stage() / swap.SCRIPTS
    places = {"UV_TOOL_DIR": str(swap.stage()), "UV_TOOL_BIN_DIR": str(scripts)}
    install = [needed("uv"), "tool", "install", "--force", *options(now, itself)]
    run(install, f"uv could not install musicctl {version}", places, swap.stage())
    said = run([new / "bin" / "musicctl", "--version"], f"musicctl {version} does not start")
    if said.strip() != f"musicctl {version}" or read(new) is None:
        raise MusicctlError(f"What uv made is not musicctl {version}. Nothing was changed.")
    swap.written_for(new, {new: environment(), scripts: now.scripts["musicctl"].parent, **more})
    swap.settle_new_environment()


def prepare(folder: Path, version: str) -> None:
    """Make and try all of the new version, from the files in `folder`. Raises `MusicctlError`."""
    with swap.new_stage():
        unpack_gui(folder, version)
        make_environment(folder / WHEEL.format(version), version, {})


def unpack_gui(folder: Path, version: str) -> None:
    """Have the GUI of `folder` in the stage, if one is installed. Raises `MusicctlError`."""
    for archive in gui.archives(version):
        gui.unpack(folder / archive, swap.stage(), version)


def put_gui(version: str) -> None:
    """The GUI of `unpack_gui` takes the place of the installed one. Raises `MusicctlError`."""
    for archive in gui.archives(version):
        gui.put(swap.stage() / archive.removesuffix(".tar.gz"))
        if not gui.is_version(version):
            raise MusicctlError(f"The GUI is not {version} after it was installed.")


def starts_as(version: str) -> None:
    """Raises `MusicctlError` when the installed command does not start, or is not `version`."""
    said = run([receipt().scripts["musicctl"], "--version"], "The new musicctl does not start").strip()
    if said != f"musicctl {version}":
        raise MusicctlError(f"The command is not musicctl {version} after it was installed.")


def put(folder: Path, version: str, open_gui: Sequence[str]) -> str:
    """The command and the GUI take their places. Raises `MusicctlError`; then both are as before."""
    with swap.swapped(version):
        put_gui(version)
        starts_as(version)
    return ""
