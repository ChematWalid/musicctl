"""What a theme can say: one table for the files, the command, the editor of the GUI and the guide."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from ..errors import UsageError
from ..registry import nearest

type Kind = Literal["colour", "accent", "number", "choice"]
type Values = dict[str, Any]
"""What a theme says, by key: `corners`, or `dark.background` for what each side has."""

SIDES = ("light", "dark")
COVER = "cover"
"""The accent that is taken from the cover that plays."""
_COLOUR = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})")


def colour(text: object) -> str:
    """`text` as `#rrggbb` in small letters. Raises `ValueError` when it is no colour."""
    found = _COLOUR.fullmatch(text) if isinstance(text, str) else None
    if found is None:
        raise ValueError("must be a colour like #1a2b3c")
    digits = found[1].lower()
    return f"#{digits if len(digits) == 6 else ''.join(2 * digit for digit in digits)}"


def accent(text: object) -> str:
    """The same for an accent, which can be that of the cover."""
    try:
        return COVER if text == COVER else colour(text)
    except ValueError as exc:
        raise ValueError(f'{exc}, or "{COVER}" for that of the cover that plays') from exc


@dataclass(frozen=True)
class Field:
    """
    One thing that a theme can change.

    Attributes:
        choices: Each value of a choice with its label.
        more: Rarely needed: the editor shows it after the usual ones.
    """

    name: str
    kind: Kind
    group: str
    label: str
    help: str = ""
    min: int = 0
    max: int = 0
    choices: tuple[tuple[str, str], ...] = ()
    more: bool = False

    @property
    def keys(self) -> tuple[str, ...]:
        """Where it is in a file: colours are there for each side."""
        both = self.kind in ("colour", "accent")
        return tuple(f"{side}.{self.name}" for side in SIDES) if both else (self.name,)

    def check(self, value: object) -> str | int:
        """`value` as it is kept. Raises `ValueError` that says what it can be."""
        if self.kind == "colour":
            return colour(value)
        if self.kind == "accent":
            return accent(value)
        if self.kind == "number":
            if type(value) is not int or not self.min <= value <= self.max:
                raise ValueError(f"must be a whole number from {self.min} to {self.max}")
            return value
        names = [name for name, _ in self.choices]
        if not isinstance(value, str) or value not in names:
            raise ValueError(f"must be one of: {', '.join(names)}")
        return value


COLOURS, SHAPE, TEXT, MOTION = "Colours", "Shape", "Text", "Motion"

FIELDS = (
    Field("background", "colour", COLOURS, "Page"),
    Field("surface", "colour", COLOURS, "Cards and fields"),
    Field("shelf", "colour", COLOURS, "Sidebar and player bar"),
    Field("text", "colour", COLOURS, "Text"),
    Field("quiet_text", "colour", COLOURS, "Quiet text"),
    Field("accent", "accent", COLOURS, "Accent", "Buttons, links and what is selected."),
    Field("error", "colour", COLOURS, "Errors"),
    Field("muted", "colour", COLOURS, "Under the pointer", more=True),
    Field("button", "colour", COLOURS, "Plain buttons", more=True),
    Field("border", "colour", COLOURS, "Borders", more=True),
    Field("strong_border", "colour", COLOURS, "Strong borders", more=True),
    Field("success", "colour", COLOURS, "Signs that something worked", more=True),
    Field("warning", "colour", COLOURS, "Signs of warnings", more=True),
    Field("hint", "colour", COLOURS, "Hints", more=True),
    Field("hint_text", "colour", COLOURS, "Text of hints", more=True),
    Field(
        "now_playing",
        "choice",
        COLOURS,
        "Now playing",
        "Also the background of “Your year”.",
        choices=((COVER, "In the colours of the cover"), ("plain", "In the colours of the theme")),
    ),
    Field("corners", "number", SHAPE, "Roundness of corners", max=16),
    Field("row_height", "number", SHAPE, "Height of rows", min=24, max=48),
    Field("control_height", "number", SHAPE, "Height of buttons and fields", min=28, max=44),
    Field("text_size", "number", TEXT, "Size of text", "That of the desktop is added to it.", min=12, max=18),
    Field(
        "motion",
        "choice",
        MOTION,
        "Motion",
        "Where the desktop asks for less, nothing moves.",
        choices=(("normal", "Normal"), ("less", "Less"), ("none", "None")),
    ),
    Field(
        "sides",
        "choice",
        "Light or dark",
        "It is for",
        choices=(("both", "Light and dark"), ("light", "Light only"), ("dark", "Dark only")),
    ),
)

BY_KEY = {key: field for field in FIELDS for key in field.keys}


def label(key: str) -> str:
    """The field `key` in words, such as "Quiet text (dark)"."""
    side, _, name = key.rpartition(".")
    return f"{BY_KEY[key].label} ({side})" if side else BY_KEY[name].label


def in_file(data: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """What the document `data` of a file has, with the keys of `Values`."""
    for name, value in data.items():
        if name in SIDES and isinstance(value, dict):
            yield from ((f"{name}.{inner}", part) for inner, part in value.items())
        else:
            yield name, value


def assigned(text: str) -> tuple[str, str | int]:
    """
    `FIELD=VALUE` as somebody types it.

    Raises:
        UsageError: If there is no such field, or it cannot be that.
    """
    key, equals, value = text.partition("=")
    if not equals:
        raise UsageError(f"Not FIELD=VALUE: {text}")
    if key not in BY_KEY:
        raise UsageError(f"Unknown field of a theme: {key}{nearest(key, BY_KEY)}")
    field = BY_KEY[key]
    try:
        is_number = field.kind == "number" and re.fullmatch(r"-?[0-9]{1,9}", value)
        return key, field.check(int(value) if is_number else value)
    except ValueError as exc:
        raise UsageError(f"{key} {exc}") from exc
