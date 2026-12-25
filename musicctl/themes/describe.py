"""The themes as `musicctl theme list` gives them to the GUI."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from ..core.config import MusicConfig
from .fields import FIELDS, accent
from .readable import Unreadable, corrected, unreadable
from .store import BRIGHTNESS, OF_THEME, PRESENT, Theme, chosen, folder, named, ready, themes, why_unusable


def described(theme: Theme) -> dict[str, Any]:
    """One theme with all of its values, and what is hard to read in it."""
    values, usable = theme.values, not theme.problem
    return {
        "name": theme.name,
        "about": theme.said.about,
        "own": theme.own,
        "copied_from": theme.said.copied_from,
        "stamp": theme.stamp,
        "problem": theme.problem,
        "values": values,
        "unknown": list(theme.said.unknown),
        "unreadable": [asdict(pair) for pair in unreadable(values)] if usable else [],
        "corrected": corrected(values) if usable else {},
    }


def fields() -> list[dict[str, Any]]:
    """The table of the fields, for the editor."""
    names = ("name", "kind", "group", "label", "help", "min", "max", "more")
    return [
        {name: getattr(field, name) for name in names}
        | {"keys": list(field.keys), "choices": [{"value": v, "label": label} for v, label in field.choices]}
        for field in FIELDS
    ]


def _problem(found: Sequence[Theme], name: str) -> str:
    """Why the theme `name`, which the settings say, is not the one that is on."""
    theme = named(found, name)
    if theme is None:
        return f"There is no theme '{name}' any more."
    return why_unusable(theme) if theme.problem else ""


def look(cfg: MusicConfig, found: Sequence[Theme]) -> dict[str, Any]:
    """What is on. Whatever is wrong in the settings or in a file, there is always one."""
    section, problems = cfg.section("gui"), []
    if problem := _problem(found, chosen(cfg)):
        problems.append(f"{problem} The usual look is on instead.")
    theme = (named(found, chosen(cfg)) if not problem else None) or ready()[0]
    brightness, colour = str(section.get("brightness", "desktop")), section.get("accent", OF_THEME)
    if brightness not in BRIGHTNESS:
        problems.append(f"gui.brightness cannot be '{brightness}'.")
        brightness = "desktop"
    try:
        colour = OF_THEME if colour == OF_THEME else accent(colour)
    except ValueError as exc:
        problems.append(f"gui.accent {exc}.")
        colour = OF_THEME
    return {
        "theme": theme.name,
        "values": theme.values,
        "brightness": brightness,
        "accent": colour,
        "problem": " ".join(problems),
    }


def listing(cfg: MusicConfig) -> dict[str, Any]:
    """All themes, the one that is on, and what a theme can say."""
    found = themes(cfg)
    return {
        "look": look(cfg, found),
        "present": PRESENT,
        "folder": str(folder(cfg)),
        "fields": fields(),
        "themes": [described(theme) for theme in found],
    }


def in_words(pairs: Sequence[Unreadable]) -> str:
    """What is hard to read, for people."""
    return "\n".join(
        f"      {pair.words} is hard to read ({pair.side}): {pair.contrast} to 1, and {pair.least:g} is needed"
        for pair in pairs
    )
