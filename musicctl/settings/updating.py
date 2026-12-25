"""The settings for new versions of musicctl itself."""

from __future__ import annotations

from ..updates.mode import ASK, SETTING
from . import choices
from .base import Setting

UPDATES = [
    Setting(
        SETTING,
        "choice",
        "When there is a new version",
        ASK,
        "GitHub is asked once a day, and is told nothing about you or your music. By itself, musicctl updates only "
        "while the GUI is closed, no music plays and it has nothing else to do.",
        choices=choices.update_modes,
    ),
]
