"""The ways in which musicctl can have been installed, and what an update is for each."""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..platform.release import GUI_ARCHIVE
from . import clone, gui, receipt, with_setup, with_uv
from .mark import environment

BY_ANOTHER = (
    "musicctl was installed by another program, such as pip or that of your system: update it with that one."
)
BY_UV_ELSEWHERE = (
    "Here only a musicctl of the installer updates itself: get the installer from the page of the release."
)


def _nothing() -> str:
    return ""


@dataclass(frozen=True)
class Kind:
    """
    One way.

    Attributes:
        lasting_problem: Why it can never be updated here ("": it can).
        problem: The same, and why not now.
        files: What it needs of the release with this version.
        prepare: Makes and tries all that it can before anything is changed.
        put: Puts it in place, and gives the identity of the program that goes on with that ("": it is done). The
            arguments are the folder with the files, the version, and whether to open the GUI at the end.
        gui_may_be_open: Whether it closes and opens the GUI itself.
    """

    name: str
    lasting_problem: Callable[[], str] = _nothing
    problem: Callable[[], str] = _nothing
    files: Callable[[str], list[str]] = lambda version: []
    prepare: Callable[[Path, str], None] = lambda folder, version: None
    put: Callable[[Path, str, Sequence[str]], str] = lambda folder, version, open_gui: ""
    gui_may_be_open: bool = False


WINDOWS = Kind("windows", files=with_setup.files, put=with_setup.put, gui_may_be_open=True)
UV = Kind(
    "uv",
    with_uv.lasting_problem,
    with_uv.lasting_problem,
    lambda version: [with_uv.WHEEL.format(version), *gui.archives(version)],
    with_uv.prepare,
    with_uv.put,
)
CHECKOUT = Kind("checkout", clone.lasting_problem, clone.problem, gui.archives, clone.prepare, clone.put)


def _other(why: str) -> Kind:
    return Kind("other", lambda: why, lambda: why)


def present() -> Kind:
    """How this musicctl was installed."""
    if getattr(sys, "frozen", False):
        return WINDOWS
    found = receipt.read(environment())
    if found is None or not (found.clone or found.is_of_a_file) or receipt.ITSELF not in found.scripts:
        return _other(BY_ANOTHER)
    if not GUI_ARCHIVE:
        return _other(BY_UV_ELSEWHERE)
    return CHECKOUT if found.clone else UV
