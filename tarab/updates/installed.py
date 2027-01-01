"""Which version is installed, when the command and the GUI can differ. What is outdated is decided here alone."""

from __future__ import annotations

from .. import __version__
from . import gui
from .versions import is_newer


def oldest() -> str:
    """The version of the command or of the GUI, whichever is older. A GUI that does not say its own does not count."""
    of_gui = gui.version()
    return of_gui if of_gui and is_newer(__version__, than=of_gui) else __version__


def is_older_than(version: str) -> bool:
    """Whether the command, the GUI or both came before `version`."""
    return is_newer(version, than=oldest())


def only_the_gui_is_older_than(version: str) -> bool:
    """Whether the command needs no update to `version`, and the GUI does."""
    return is_older_than(version) and not is_newer(version, than=__version__)
