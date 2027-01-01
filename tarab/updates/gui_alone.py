"""An update of the GUI of Linux when the command needs none: nothing else is touched, however that was installed."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from ..core.signals import on_stop
from . import gui
from .release import Release


def files(release: Release) -> list[str]:
    """The archive with the GUI."""
    return gui.archives(release.version)


def put(folder: Path, version: str, open_gui: Sequence[str]) -> str:
    """The GUI in `folder` is tried and takes its place. Raises `TarabError`; then the one before is there."""
    with TemporaryDirectory(dir=folder) as made:
        stage = Path(made)
        unpacked = [gui.unpack(folder / archive, stage, version) for archive in gui.archives(version)]
        with on_stop(lambda: None):
            gui.save(stage)
            try:
                for new in unpacked:
                    gui.put(new, version)
            except BaseException:
                gui.put_back(stage)
                raise
            gui.settle()
    return ""
