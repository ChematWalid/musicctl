"""The fonts that the GUI can have. This is the only list of them: the GUI asks for it as every setting."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..errors import UnreadableError
from ..platform.fonts import font_files
from .font_file import ENDINGS, SCRIPTS, Family, families
from .store import settings

log = logging.getLogger("musicctl")

FONTS = ("font", "title_font")
"""The settings of the group `gui`."""
LATIN = "Latin"


@lru_cache(maxsize=4096)
def _families(file: Path, changed: int) -> tuple[Family, ...]:
    """Those in `file`, which was `changed` then. A damaged one has none."""
    try:
        return tuple(families(file))
    except (OSError, ValueError, UnreadableError) as exc:
        log.debug("The font %s is left out: %s", file, exc)
        return ()


def _changed(file: Path) -> int:
    try:
        return file.stat().st_mtime_ns
    except OSError:
        return 0


def installed() -> list[Family]:
    """The families with Latin letters, by name."""
    files = [file for file in font_files() if file.suffix.lower() in ENDINGS]
    found = [family for file in files for family in _families(file, _changed(file))]
    known = {it.name.casefold(): it for it in found if LATIN in it.scripts and not it.name.startswith(".")}
    return [known[name] for name in sorted(known)]


def named(name: str) -> Family | None:
    """The installed family `name`, also in other capitals."""
    return next((it for it in installed() if it.name.casefold() == name.casefold()), None)


def missing(family: Family) -> str:
    """Says which letters come from other fonts ("": none)."""
    scripts = [script for script in SCRIPTS if script not in family.scripts]
    return f"{' and '.join(scripts)} letters come from the usual fonts." if scripts else ""


def chosen(cfg: MusicConfig, name: str) -> str:
    """The font that the settings say ("": the usual one)."""
    return str(cfg.section("gui").get(name) or "")


def worn(cfg: MusicConfig) -> dict[str, Any]:
    """
    What the GUI has from its next start on.

    `settings` and `stamp` tell the GUI at its start whether this still holds: the file, and when it was changed.
    """
    wanted = {name: chosen(cfg, name) for name in FONTS}
    found = {name: named(font) if font else None for name, font in wanted.items()}
    file = settings(cfg)
    return {
        **{name: family.name if family else "" for name, family in found.items()},
        "problems": {
            name: f"The font “{font}” is not installed. The usual one is on instead."
            for name, font in wanted.items()
            if font and not found[name]
        },
        "settings": str(file.resolve()),
        "stamp": str(_changed(file)),
    }
