"""
Whether the colours of a theme can be read, and the nearest ones that can.

This is the only place that says so: `musicctl theme`, the GUI and the tests of the ready-made themes go by it. What is
drawn has the nearest colours unless the user keeps their own. The limits for texts and signs are those of WCAG 2.2 AA.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from colorsys import hls_to_rgb, rgb_to_hls
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .fields import BY_KEY, COVER, SIDES, Values

FOR_TEXT = 4.5
FOR_SIGNS = 3.0
FOR_EDGES = 1.75
"""For the borders of controls, which also have a name and a fill: as clear as in the present look."""
FOR_LINES = 1.15
"""For lines between parts, and for the empty part of the bars for the volume and the place in the song."""
FOR_LIGHT = 1.1
"""For the light under the pointer and behind what is open, which is large."""
TINT = 0.14
"""How strongly the accent tints a selected row."""
COVER_LIGHTEST, COVER_DARKEST = "#d0d0d0", "#555555"
"""The accents of covers on a dark and a light page that tint a selected row most."""
COVER_READS = 4.6
STEPS = 255
ENDS = WHITE, BLACK = "#ffffff", "#000000"
SELECTED = "selected"
"""A background that is mixed from two colours."""
PLAIN = ("background", "surface", "muted", "shelf")
GROUNDS = (*PLAIN, "button")

type Rgb = tuple[float, float, float]
type Side = dict[str, str]
"""The colours of one side by the name of the field."""


@dataclass(frozen=True)
class Pair:
    """What is written or drawn in the colour `text`, and on what."""

    text: str
    backs: tuple[str, ...]
    least: float = FOR_TEXT


PAIRS = (
    Pair("muted", ("background",), FOR_LIGHT),
    Pair("accent", (*PLAIN, SELECTED)),
    Pair("text", (*GROUNDS, SELECTED)),
    Pair("quiet_text", (*PLAIN, SELECTED)),
    Pair("error", PLAIN),
    Pair("success", ("background", "surface"), FOR_SIGNS),
    Pair("warning", ("background", "surface"), FOR_SIGNS),
    Pair("hint_text", ("hint",)),
    Pair("border", ("background", "shelf"), FOR_LINES),
    Pair("strong_border", ("background", "surface"), FOR_EDGES),
)
"""All that meet in the GUI, in the order in which they are corrected. Badges get a fitting text from CPUI.

The ring of the keyboard has the accent, and a selected row is tinted by it; handles of songs and icons have the quiet
text.
"""

PLACES = {
    "background": "the page",
    "surface": "cards and fields",
    "muted": "what is under the pointer",
    "shelf": "the sidebar and the player bar",
    "button": "plain buttons",
    SELECTED: "a selected row",
    "hint": "a hint",
}


@dataclass(frozen=True)
class Unreadable:
    """
    Two colours of one side that are too alike.

    Attributes:
        key: The field of the text.
        colours: That of the text, and that behind it.
    """

    side: str
    key: str
    back: str
    words: str
    contrast: float
    least: float
    colours: tuple[str, str]


def _rgb(colour: str) -> Rgb:
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return red, green, blue


def _hex(rgb: Iterable[float]) -> str:
    return "#" + "".join(f"{round(min(max(part, 0), 1) * 255):02x}" for part in rgb)


@lru_cache(maxsize=1 << 14)
def _luminance(colour: str) -> float:
    parts = [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in _rgb(colour)]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(one: str, other: str) -> float:
    """The contrast of WCAG 2 between two colours: from 1 to 21."""
    low, high = sorted((_luminance(one), _luminance(other)))
    return (high + 0.05) / (low + 0.05)


@lru_cache(maxsize=1 << 14)
def _tinted(back: str, colour: str) -> str:
    return _hex(a + (b - a) * TINT for a, b in zip(_rgb(back), _rgb(colour), strict=True))


def _is_dark(colour: str) -> bool:
    red, green, blue = _rgb(colour)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue < 0.5


def _nearest(colour: str, fits: Callable[[str], bool]) -> str | None:
    """`colour`, as little lighter or darker as `fits`; its hue stays. None when neither black nor white does."""
    if fits(colour):
        return colour
    if not any(map(fits, ENDS)):
        return None
    hue, light, full = rgb_to_hls(*_rgb(colour))
    for step in range(1, STEPS + 1):
        for way in (step, -step):
            moved = min(max(light + way / STEPS, 0.0), 1.0)
            if fits(found := _hex(hls_to_rgb(hue, moved, full))):
                return found
    return None


def _accent(side: Mapping[str, str]) -> str:
    """The accent; for that of a cover, the one that is hardest for the text on a selected row."""
    if side["accent"] != COVER:
        return side["accent"]
    return _hardest_cover(_is_dark(side["background"]), tuple(side[name] for name in PLAIN))


@lru_cache(maxsize=1 << 10)
def _hardest_cover(dark: bool, backs: tuple[str, ...]) -> str:
    hardest, end = (COVER_LIGHTEST, WHITE) if dark else (COVER_DARKEST, BLACK)
    return _nearest(hardest, lambda it: all(contrast(it, back) >= COVER_READS for back in backs)) or end


def _behind(side: Mapping[str, str], back: str) -> list[str]:
    """The colours of the background `back`."""
    if back == SELECTED:
        accent = _accent(side)
        return [_tinted(side[name], accent) for name in ("background", "surface")]
    return [side[back]]


def _fails(side: Mapping[str, str], pair: Pair) -> list[tuple[str, float, str]]:
    """Where `pair` cannot be read: on what, with which contrast, and the colour there."""
    text = side[pair.text]
    if text == COVER:
        return []
    found = []
    for back in pair.backs:
        least, colour = min((contrast(text, behind), behind) for behind in _behind(side, back))
        if least < pair.least:
            found.append((back, least, colour))
    return found


def _sides(values: Values) -> dict[str, Side]:
    """The colours of the sides that the theme is for."""
    kinds = {key for key, field in BY_KEY.items() if field.kind in ("colour", "accent")}
    wanted = [side for side in SIDES if values["sides"] in ("both", side)]
    return {
        side: {key.rpartition(".")[2]: values[key] for key in kinds if key.startswith(f"{side}.")}
        for side in wanted
    }


def unreadable(values: Values) -> list[Unreadable]:
    """All pairs of a whole theme that are hard to read."""
    return [
        Unreadable(
            side,
            f"{side}.{pair.text}",
            back,
            f"{BY_KEY[f'{side}.{pair.text}'].label} on {PLACES[back]}",
            round(least, 1),
            pair.least,
            (colours[pair.text], colour),
        )
        for side, colours in _sides(values).items()
        for pair in PAIRS
        for back, least, colour in _fails(colours, pair)
    ]


@dataclass(frozen=True)
class Correction:
    """A colour that is drawn as another one, so that it can be seen."""

    side: str
    key: str
    label: str
    was: str
    now: str


def corrections(values: Values) -> list[Correction]:
    """What `corrected` changes, for people."""
    return [
        Correction(key.partition(".")[0], key, BY_KEY[key].label, str(values[key]), str(now))
        for key, now in corrected(values).items()
    ]


def _with_other_texts(side: Side) -> Side | None:
    """`side` with texts that can be read; None when no text could be on all of its backgrounds."""
    side = dict(side)
    for pair in PAIRS:
        if side[pair.text] == COVER:
            continue

        def fits(colour: str, pair: Pair = pair) -> bool:
            return not _fails({**side, pair.text: colour}, pair)

        found = _nearest(side[pair.text], fits)
        if found is None:
            return None
        side[pair.text] = found
    return side


def _with_other_grounds(side: Side) -> Side:
    """`side` with backgrounds that are all light or all dark enough for one text; those that are stay."""

    def towards(end: str) -> dict[str, str]:
        def fits(colour: str) -> bool:
            return contrast(end, _tinted(colour, end)) >= COVER_READS

        return {name: _nearest(side[name], fits) or side[name] for name in GROUNDS}

    def moved(grounds: dict[str, str]) -> float:
        return sum(
            abs(a - b) for name in GROUNDS for a, b in zip(_rgb(side[name]), _rgb(grounds[name]), strict=True)
        )

    light, dark = towards(WHITE), towards(BLACK)
    return {**side, **(light if moved(light) <= moved(dark) else dark)}


@lru_cache(maxsize=256)
def _corrected(values: tuple[tuple[str, Any], ...]) -> Values:
    found: Values = {}
    for side, colours in _sides(dict(values)).items():
        better = _with_other_texts(colours) or _with_other_texts(_with_other_grounds(colours)) or colours
        found |= {f"{side}.{name}": better[name] for name in better if better[name] != colours[name]}
    return found


def corrected(values: Values) -> Values:
    """
    What to change so that all can be read, and as little as that takes: the lightness moves, the hue stays.

    A text moves before its background does: that only moves where no text could be read on all of them.
    """
    return dict(_corrected(tuple(sorted(values.items()))))
