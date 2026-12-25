"""What can be done with themes: choose one, copy, change, rename and delete those of the user, and bring one in."""

from __future__ import annotations

import copy as copying
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..core.toml import dump_toml, set_key
from ..errors import NameTakenError, UnreadableError, UnusableFileError, UsageError
from .changes import BYTES, Place, apply, changing
from .fields import Values
from .file import ENDING, Said, document, parse, read, text_of, why_not
from .fonts import FONTS
from .readable import corrected
from .store import Theme, chosen, find, folder, keeps, kept, named, ready, themes, usable_name


@dataclass(frozen=True)
class Wish:
    """
    What to save.

    Attributes:
        readable: Change what is hard to read too.
        turn_on: Turn the theme on afterwards.
        keep: Whether its colours stay where they are hard to read; None leaves that as it is.
    """

    values: Values
    readable: bool = False
    turn_on: bool = False
    keep: bool | None = None


def _keeping(place: Place, name: str, keep: bool) -> dict[str, Any]:
    """The setting with the themes that keep their colours, with `name` or without it; {} if that is so already."""
    if keeps(place.cfg, name) == keep:
        return {}
    others = [it for it in kept(place.cfg) if it.casefold() != name.casefold()]
    return {"keep_colours": [*others, name] if keep else others or None}


@changing
def use(
    place: Place, name: str, brightness: str = "", keep: bool | None = None, usual_fonts: bool = False
) -> Theme:
    """
    Turn the theme `name` on.

    Args:
        brightness: Which side of it, for this and every other theme; "" leaves that as it is.
        keep: Whether its colours stay where they are hard to read; None leaves that as it is.
        usual_fonts: Go back to the fonts of musicctl too.
    """
    theme = find(place.cfg, name)
    chosen: dict[str, Any] = {"theme": theme.name}
    if usual_fonts:
        chosen |= dict.fromkeys(FONTS)
    if brightness:
        chosen["brightness"] = brightness
    if keep is not None:
        chosen |= _keeping(place, theme.name, keep)
    apply(place, {}, chosen)
    return theme


def drafted(place: Place, name: str, values: Values, readable: bool = False) -> Theme:
    """The theme `name` with other `values`, and with colours that can be read if wanted; nothing is written."""
    theme = find(place.cfg, name)
    said = {**theme.said.values, **values}
    if readable:
        said |= corrected({**theme.values, **values})
    return replace(theme, said=replace(theme.said, values=said))


def is_free(place: Place, name: str) -> bool:
    """Whether no theme has this name."""
    return named(themes(place.cfg), name) is None


def _credit(said: Said) -> dict[str, str | list[str]]:
    """Where its colours are from: that goes with them."""
    return {"family": said.family, "source": said.source, "licence": said.licence}


def _free_name(place: Place, name: str) -> str:
    usable = usable_name(name)
    if not is_free(place, usable):
        raise NameTakenError(f"There is a theme '{usable}' already: choose another name.")
    return usable


def _own(place: Place, name: str) -> Theme:
    """A theme of the user, also a damaged one."""
    theme = named(themes(place.cfg), name) or find(place.cfg, name)
    if not theme.own:
        raise UsageError(f"'{theme.name}' belongs to musicctl and stays as it is: change a copy of it.")
    return theme


def _is_on(place: Place, theme: Theme) -> bool:
    return chosen(place.cfg).casefold() == theme.name.casefold()


def _with(document: dict[str, Any], values: Values) -> dict[str, Any]:
    """All that a file says, with other values."""
    data = copying.deepcopy(document)
    for key, value in values.items():
        side, _, name = key.rpartition(".")
        (data.setdefault(side, {}) if side else data)[name] = value
    return data


def _edited(theme: Theme, values: Values) -> str:
    """The text of its file with other values. Comments stay where the layout of the file allows it."""
    text = text_of(read(theme.path.resolve()))
    try:
        for key, value in values.items():
            text = set_key(text, tuple(key.split(".")), value)
    except ValueError:
        return dump_toml(_with(theme.said.document, values))
    return text


def _made(place: Place, name: str, text: str, wish: Wish | None = None, was: str = "") -> Theme:
    """Write the theme `name`, once `text` is known to be one, and turn it on if the `wish` is that."""
    data, file = text.encode(), f"{name}{ENDING}"
    said = parse(data)
    chosen: dict[str, Any] = {"theme": name} if wish and wish.turn_on else {}
    if wish and wish.keep is not None:
        chosen |= _keeping(place, name, wish.keep)
    apply(place, {file: data.decode(BYTES)}, chosen, was)
    return Theme(name, True, folder(place.cfg) / file, said)


@changing
def change(place: Place, name: str, wish: Wish, was: str = "") -> Theme:
    """Change a theme of the user. `was` is the stamp that its file must have still."""
    theme = _own(place, name)
    wanted = drafted(place, theme.name, wish.values, wish.readable).said.values
    other = {key: value for key, value in wanted.items() if theme.said.values.get(key) != value}
    return _made(place, theme.name, _edited(theme, other), wish, was)


@changing
def copy(place: Place, source: str, name: str, wish: Wish) -> Theme:
    """Make the theme `name` like `source` with what is wished for. It says only what the present look has not."""
    draft, present = drafted(place, source, wish.values, wish.readable), ready()[0].said.values
    usable = _free_name(place, name)
    own = {key: value for key, value in draft.values.items() if value != present[key]}
    return _made(
        place,
        usable,
        document({"name": usable, "copied_from": draft.name, **_credit(draft.said)}, own),
        wish,
    )


@changing
def rename(place: Place, name: str, new: str) -> str:
    """Give a theme of the user another name, and return the one that it has now."""
    theme, usable = _own(place, name), usable_name(new)
    find(place.cfg, theme.name)
    if usable.casefold() != theme.name.casefold():
        usable = _free_name(place, new)
    if usable != theme.name:
        files = {f"{usable}{ENDING}": read(theme.path.resolve()).decode(BYTES), theme.path.name: None}
        chosen: dict[str, Any] = {"theme": usable} if _is_on(place, theme) else {}
        if keeps(place.cfg, theme.name):
            others = [it for it in kept(place.cfg) if it.casefold() != theme.name.casefold()]
            chosen["keep_colours"] = [*others, usable]
        apply(place, files, chosen)
    return usable


@changing
def delete(place: Place, name: str) -> Theme:
    """Delete a theme of the user. If it is on, the present look is."""
    theme = _own(place, name)
    chosen: dict[str, Any] = {"theme": None} if _is_on(place, theme) else {}
    apply(place, {theme.path.name: None}, chosen | _keeping(place, theme.name, False))
    return theme


def offered(file: Path) -> Said:
    """
    What the theme in `file` says, which may be from anybody.

    Raises:
        UsageError: If it is no theme.
        UnusableFileError: If it cannot be read, or is a link.
    """
    try:
        return parse(read(file))
    except UnreadableError as exc:
        raise UnusableFileError(f"{file} cannot be read: {exc.reason}.", file.parent) from exc
    except ValueError as exc:
        raise UsageError(f"{file.name} is no theme: {why_not(exc)}.") from exc


@changing
def bring(place: Place, file: Path, name: str = "") -> Theme:
    """
    Take over the theme in `file` without turning it on.

    Only the fields that are known come along; `said.unknown` names the others. What the file says that it is called
    is only a proposal: it goes through the same cleaning as any name.
    """
    said = offered(file)
    usable = _free_name(place, name or said.name or file.stem)
    made = _made(
        place,
        usable,
        document(
            {"name": usable, "about": said.about, **_credit(said), "tags": list(said.tags)}, said.values
        ),
    )
    return replace(made, said=said)


def shared(theme: Theme) -> str:
    """The text of a file for other computers: it says every field, as the present look may be another one there."""
    return document(
        {"name": theme.name, "about": theme.said.about, **_credit(theme.said), "tags": list(theme.said.tags)},
        theme.values,
    )
