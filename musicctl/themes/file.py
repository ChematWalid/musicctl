"""Theme files, which may come from anybody: small texts of colours, numbers and choices."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.config import MARK
from ..core.toml import dump_toml
from ..errors import UnreadableError
from ..platform.reading import read_part
from .fields import BY_KEY, SIDES, Values, in_file

FORMAT = 1
ENDING = ".toml"
MAX_BYTES = 64 * 1024
MAX_FIELDS = 200
MAX_TAGS = 10
MAX_WORDS = 200
"""The most letters of a text about a theme."""
TEXTS = ("name", "about", "copied_from", "family", "source", "licence")
ABOUT = ("format", "tags", *TEXTS)
"""What a file says besides the fields."""


@dataclass(frozen=True)
class Said:
    """
    What a file says.

    Attributes:
        values: The fields that it changes.
        family: What it has in common with others, such as `Catppuccin`.
        source: Where its colours are from, and the `licence` of that.
        tags: Which kinds of theme it is, such as `pink`.
        unknown: Fields that this version does not know, as a newer one may write them.
        document: All of it.
    """

    values: Values
    name: str = ""
    about: str = ""
    copied_from: str = ""
    family: str = ""
    source: str = ""
    licence: str = ""
    tags: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    document: dict[str, Any] = field(default_factory=dict)


def read(path: Path) -> bytes:
    """
    What is in a theme file, which is no link and not large.

    Raises:
        ValueError: If it is too large.
        UnreadableError: If it cannot be read, or is a link or no file.
    """
    data, (size, _) = read_part(path, 0, MAX_BYTES + 1)
    if max(size, len(data)) > MAX_BYTES:
        raise ValueError(f"it is larger than {MAX_BYTES // 1024} KB, which no theme is")
    return data


def text_of(data: bytes) -> str:
    """What is in a file, as text. Raises `ValueError` when it is not UTF-8."""
    return data.decode("utf-8").removeprefix(MARK).replace("\r\n", "\n")


def parse(data: bytes) -> Said:
    """
    What a file with `data` says.

    Raises:
        ValueError: If it is no theme, or a field cannot be what it says; the message names the field.
    """
    try:
        document = tomllib.loads(text_of(data))
    except RecursionError as exc:
        raise ValueError("it is nested too deeply") from exc
    said = dict(in_file(document))
    if len(said) > MAX_FIELDS:
        raise ValueError(f"it has more than {MAX_FIELDS} fields")
    values: Values = {}
    for key, value in said.items():
        if key in BY_KEY:
            try:
                values[key] = BY_KEY[key].check(value)
            except ValueError as exc:
                raise ValueError(f"{key} {exc}") from exc
    if wrong := next((side for side in SIDES if not isinstance(document.get(side, {}), dict)), ""):
        raise ValueError(f"{wrong} must be a table with colours")
    texts = {name: words(document.get(name)) for name in TEXTS}
    unknown = tuple(words(key) for key in said if key not in BY_KEY and key not in ABOUT)
    return Said(values, **texts, tags=_tags(document.get("tags")), unknown=unknown, document=document)


def _tags(value: object) -> tuple[str, ...]:
    found = value if isinstance(value, list) else []
    return tuple(filter(None, map(words, found[:MAX_TAGS])))


def words(value: object) -> str:
    """A text about a theme as it can be shown: one short line, or "" when it is none."""
    text = value if isinstance(value, str) else ""
    return "".join(letter for letter in text if letter.isprintable())[:MAX_WORDS].strip()


def why_not(exc: ValueError | UnreadableError) -> str:
    """Why a file is no theme, in words."""
    if isinstance(exc, UnreadableError):
        return exc.reason
    return "it is no text in UTF-8" if isinstance(exc, UnicodeDecodeError) else str(exc)


def document(about: Mapping[str, str | list[str]], values: Values) -> str:
    """The text of a file that says `values`, and what it is `about` where that is known."""
    data: dict[str, Any] = {"name": about["name"], "format": FORMAT}
    data |= {name: text for name, text in about.items() if text}
    for key in BY_KEY:
        if key in values:
            side, _, name = key.rpartition(".")
            (data.setdefault(side, {}) if side else data)[name] = values[key]
    return dump_toml(data)
