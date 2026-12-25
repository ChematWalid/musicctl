"""The themes as `musicctl theme list` gives them to the GUI."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from ..core.config import MusicConfig
from . import fonts
from .fields import FIELDS, Values, accent
from .readable import Unreadable, corrected, corrections, unreadable
from .store import (
    BRIGHTNESS,
    OF_THEME,
    PRESENT,
    Theme,
    chosen,
    folder,
    keeps,
    named,
    ready,
    themes,
    why_unusable,
)
from .tags import tags


def worn(values: Values, keep: bool) -> Values:
    """The values as they are drawn: with colours that can be read, unless the user wants to `keep` theirs."""
    return values if keep else {**values, **corrected(values)}


def described(theme: Theme, keep: bool = False) -> dict[str, Any]:
    """
    One theme with all of its values, and what is hard to read in it.

    `unreadable` is about its own colours, and `corrections` are what is drawn instead unless the user wants to `keep`
    them.
    """
    values, usable = theme.values, not theme.problem
    return {
        "name": theme.name,
        "about": theme.said.about,
        "own": theme.own,
        "copied_from": theme.said.copied_from,
        "family": theme.said.family,
        "source": theme.said.source,
        "licence": theme.said.licence,
        "tags": tags(theme.said.tags, values) if usable else [],
        "stamp": theme.stamp,
        "problem": theme.problem,
        "values": values,
        "unknown": list(theme.said.unknown),
        "unreadable": [asdict(pair) for pair in unreadable(values)] if usable else [],
        "corrected": corrected(values) if usable else {},
        "corrections": [asdict(it) for it in corrections(values)] if usable else [],
        "keeps": keep,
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
    keep = keeps(cfg, theme.name)
    values = worn(theme.values, keep)
    return {
        "theme": theme.name,
        "values": values,
        "corrections": [] if keep else [asdict(it) for it in corrections(theme.values)],
        "unreadable": [asdict(pair) for pair in unreadable(values)],
        "brightness": brightness,
        "accent": colour,
        "problem": " ".join(problems),
    }


def listing(cfg: MusicConfig) -> dict[str, Any]:
    """All themes, the one that is on, and what a theme can say."""
    found = themes(cfg)
    return {
        "look": look(cfg, found),
        "fonts": fonts.worn(cfg),
        "present": PRESENT,
        "folder": str(folder(cfg)),
        "fields": fields(),
        "themes": [described(theme, keeps(cfg, theme.name)) for theme in found],
    }


def told(theme: Theme, keep: bool) -> str:
    """What musicctl draws in other colours, and what stays hard to read, for people."""
    lines = []
    if not keep and (found := corrections(theme.values)):
        lines.append("      These are drawn a little lighter or darker, so that you can see them:")
        lines += [f"        {it.label} ({it.side}): {it.now} for {it.was}" for it in found]
        lines.append(f'      `musicctl theme use "{theme.name}" --keep-colours` keeps them as they are.')
    return "\n".join([*lines, *filter(None, [in_words(unreadable(worn(theme.values, keep)))])])


def in_words(pairs: Sequence[Unreadable]) -> str:
    """What is hard to read, for people."""
    return "\n".join(
        f"      {pair.words} is hard to read ({pair.side}): {pair.contrast} to 1, and {pair.least:g} is needed"
        for pair in pairs
    )
