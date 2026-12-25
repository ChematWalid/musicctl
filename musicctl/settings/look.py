"""The settings of how the GUI looks."""

from __future__ import annotations

from ..themes.fields import accent
from ..themes.store import OF_THEME, PRESENT
from . import choices
from .base import Setting

HOLDS = "It holds from the next start of the GUI on."
LOOK = [
    Setting(
        "gui.theme",
        "choice",
        "Theme",
        PRESENT,
        "The look of the GUI.",
        choices=choices.themes,
    ),
    Setting(
        "gui.brightness",
        "choice",
        "Light or dark",
        "desktop",
        "A theme that is only light or only dark stays so.",
        choices=choices.brightness,
    ),
    Setting(
        "gui.accent",
        "choice",
        "Accent",
        OF_THEME,
        "Or a colour like #1a7f5a. It is made lighter or darker where it could not be read.",
        choices=choices.accents,
        others=True,
        parse=lambda text: text if text == OF_THEME else accent(text),
    ),
    Setting(
        "gui.font",
        "choice",
        "Font",
        "",
        f"For all texts. {HOLDS}",
        choices=choices.fonts("font"),
    ),
    Setting(
        "gui.title_font",
        "choice",
        "Font of titles",
        "",
        f"For names of pages, playlists and songs in large letters. {HOLDS}",
        choices=choices.fonts("title_font"),
    ),
    Setting(
        "gui.keep_colours",
        "lines",
        "Themes that keep their colours",
        [],
        "What is hard to read in these is not corrected.",
        advanced=True,
    ),
]
