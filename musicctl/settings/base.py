"""What a setting is, and which values it takes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from ..core.config import MusicConfig
from ..errors import UsageError

type Kind = Literal["switch", "choice", "number", "text", "lines"]

KINDS: dict[str, tuple[type, str]] = {
    "switch": (bool, "true or false"),
    "choice": (str, "text"),
    "number": (int, "a whole number"),
    "text": (str, "text"),
    "lines": (list, 'a list like ["a"]'),
}
"""The Python type of each kind, and what it is called."""


ACTIONS = {
    "undo": "musicctl undo",
    "preview_sync": "musicctl -n sync",
    "move_library": "musicctl library move FOLDER",
    "count_plays": "musicctl timer enable watch",
    "earlier_days": "musicctl recommend days --include-earlier",
}
"""What a text of a setting may lead to, with its command. The window has a button for each."""


@dataclass(frozen=True)
class Choice:
    """
    One value that a setting can have.

    Attributes:
        usable: Whether it can work on this computer now.
        here: Whether it can work on this system at all.
        why: Why it is not usable.
        danger: What to confirm before it is chosen.
    """

    value: str
    label: str
    usable: bool = True
    here: bool = True
    why: str = ""
    danger: str = ""


@dataclass(frozen=True)
class Needs:
    """Another setting that must have one of these values, else this one does nothing."""

    key: str
    values: tuple[Any, ...]


@dataclass(frozen=True)
class Setting:
    """
    A key of the config file.

    Attributes:
        default: What holds when it is not set (None: that means something of its own, see `help`), or a function
            that finds it when it depends on the rest of the config.
        help: More about it.
        danger: What to confirm before a switch is turned on.
        action: One of `ACTIONS` that `help` or `danger` speaks of, or a function that finds the one that helps now.
        example: A text to show in an empty field.
        advanced: Rarely needed.
        choices: Finds the values it can have.
        others: Whether values that are not among the choices are taken too.
        parse: Raises `ValueError` for a text that means nothing.
    """

    key: str
    kind: Kind
    label: str
    default: Any = None
    help: str = ""
    danger: str = ""
    action: str | Callable[[MusicConfig], str] = ""
    example: str = ""
    advanced: bool = False
    min: int | None = None
    max: int | None = None
    choices: Callable[[MusicConfig], list[Choice]] | None = None
    others: bool = False
    needs: Needs | None = None
    parse: Callable[[str], object] | None = None

    def check(self, value: Any, cfg: MusicConfig) -> Any:
        """
        `value` as it is written into the config: a known name in its own spelling.

        Raises:
            UsageError: If it cannot be a value of this setting; the message says what can.
        """
        wanted, name = KINDS[self.kind]
        if type(value) is not wanted:
            raise UsageError(f"{self.key} must be {name}")
        return self._known(value, cfg)

    def _known(self, value: Any, cfg: MusicConfig) -> Any:
        if self.kind == "number":
            self._check_limits(value)
        if self.parse and value:
            try:
                self.parse(value)
            except ValueError as exc:
                raise UsageError(f"{self.key}: {exc}") from exc
        if self.choices is None or self.others:
            return value
        known = {choice.value.casefold(): choice.value for choice in self.choices(cfg)}
        found = [known.get(str(item).casefold()) for item in (value if self.kind == "lines" else [value])]
        if None in found:
            names = ", ".join(filter(None, known.values()))
            each = "may only name" if self.kind == "lines" else "must be one of"
            raise UsageError(f"{self.key} {each}: {names}")
        return found if self.kind == "lines" else found[0]

    def _check_limits(self, value: int) -> None:
        too_small, too_large = (
            self.min is not None and value < self.min,
            self.max is not None and value > self.max,
        )
        if too_small or too_large:
            limits = f"from {self.min} to {self.max}" if self.max is not None else f"{self.min} or more"
            raise UsageError(f"{self.key} must be {limits}")
