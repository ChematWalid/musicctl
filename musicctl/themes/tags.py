"""Which kind of theme one is, by its colours: so that one of many is found."""

from __future__ import annotations

from collections.abc import Sequence
from colorsys import rgb_to_hls

from .fields import COVER, SIDES, Values

PINK, COLOURFUL = "pink", "colourful"
PINKS = (300 / 360, 352 / 360)
"""The hues between violet and red."""
PALE = 0.14
"""How far the parts of a grey may be from each other."""
GREY = 0.35


def _spread(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return max(parts) - min(parts)


def _is_pink(colour: str) -> bool:
    if colour == COVER or _spread(colour) < GREY / 5:
        return False
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    hue, light, full = rgb_to_hls(red, green, blue)
    return PINKS[0] <= hue <= PINKS[1] and light > 0.3 and full > 0.25


def tags(said: Sequence[str], values: Values) -> list[str]:
    """
    Light and dark by its sides, and what its file `said`.

    One that says nothing is pink by its accent or page, and colourful where even the page has a clear colour.
    """
    sides = [side for side in SIDES if values["sides"] in ("both", side)]
    if kinds := [tag for tag in said if tag not in SIDES]:
        return [*sides, *kinds]
    found = list(sides)
    if any(_is_pink(str(values[f"{side}.{name}"])) for side in sides for name in ("accent", "background")):
        found.append(PINK)
    if any(
        _spread(str(values[f"{side}.{name}"])) >= PALE for side in sides for name in ("background", "shelf")
    ):
        found.append(COLOURFUL)
    return found
