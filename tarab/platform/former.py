"""musicctl, the former name of Tarab: what a computer has under it stays in use where it is."""

from __future__ import annotations

import os
from pathlib import Path

NAME = "musicctl"


def folder(parent: str) -> str:
    """The folder of Tarab in `parent`, which may begin with `~`: the one of musicctl if only that is there."""
    present, before = f"{parent}/tarab", f"{parent}/{NAME}"
    return present if is_there(present) or not is_there(before) else before


def library(music: str, *own: str) -> str:
    """
    The folder with the library that a user has who never chose one, in the folder `music`.

    With a folder of musicctl in `own` the user had it before, and the library may only be out of reach for now.
    """
    before = f"{music}/{NAME}"
    return before if is_there(before) or any(Path(it).name == NAME for it in own) else f"{music}/Tarab"


def is_there(path: str) -> bool:
    """Whether this folder exists."""
    return Path(path).expanduser().is_dir()


def variable(name: str) -> str:
    """The variable of the environment that counts for `name`: that of musicctl if only that is set."""
    before = name.replace("TARAB_", f"{NAME.upper()}_", 1)
    return before if os.environ.get(before) and not os.environ.get(name) else name


def unit(name: str) -> str:
    """What musicctl called the timer that is `name` now."""
    return name.replace("tarab-", f"{NAME}-", 1)
