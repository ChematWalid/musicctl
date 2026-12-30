"""The themes that there are: those of Tarab, and those of the user in `themes` beside the settings."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from ..core.config import USUAL_THEME, MusicConfig, resolve_config_path
from ..core.naming import file_title
from ..errors import UnknownNameError, UnreadableError, UnusableFileError, UsageError
from ..platform.files import read_bytes
from ..registry import nearest
from .fields import Values
from .file import ENDING, Said, parse, read, why_not, words

READY = Path(__file__).parent / "ready"
PRESENT = USUAL_THEME
"""The look that is on when nothing else is chosen. What a theme does not say is as in this one."""
BRIGHTNESS = {"desktop": "As the desktop", "light": "Light", "dark": "Dark"}
OF_THEME = "theme"
"""The accent that the theme says itself."""


@dataclass(frozen=True)
class Theme:
    """
    One theme.

    Attributes:
        own: It belongs to the user, who can change it.
        stamp: Another one after every change of the file.
        problem: Why it cannot be used.
    """

    name: str
    own: bool
    path: Path
    said: Said
    stamp: str = ""
    problem: str = ""

    @property
    def values(self) -> Values:
        """All fields."""
        return {**ready()[0].said.values, **self.said.values}


@lru_cache(maxsize=1)
def ready() -> tuple[Theme, ...]:
    """The themes of Tarab, the present look first."""
    files = sorted(READY.glob(f"*{ENDING}"), key=lambda path: (path.stem != PRESENT, path.stem.casefold()))
    return tuple(Theme(path.stem, False, path, parse(read_bytes(path))) for path in files)


def settings(cfg: MusicConfig) -> Path:
    """The file that says which theme is on."""
    return cfg.path or resolve_config_path()


def folder(cfg: MusicConfig) -> Path:
    """Where the themes of the user are."""
    return settings(cfg).parent / "themes"


def stamp(data: bytes) -> str:
    """What tells the contents of two files apart."""
    return sha256(data).hexdigest()[:16]


def _own(path: Path) -> Theme:
    """A link in this folder is one that the user made."""
    try:
        data = read(path.resolve())
        if any(theme.name.casefold() == path.stem.casefold() for theme in ready()):
            raise ValueError("a theme of Tarab has this name, so the file needs another one")
        return Theme(path.stem, True, path, parse(data), stamp(data))
    except (ValueError, UnreadableError) as exc:
        return Theme(path.stem, True, path, Said({}), problem=why_not(exc))


def themes(cfg: MusicConfig) -> list[Theme]:
    """All, those of the user after those of Tarab."""
    files = [path for path in folder(cfg).glob(f"*{ENDING}") if not path.name.startswith(".")]
    return [*ready(), *map(_own, sorted(files, key=lambda path: path.stem.casefold()))]


def named(found: Iterable[Theme], name: str) -> Theme | None:
    """The theme `name`, also in other capitals. One of the user that takes the name of another comes last."""
    alike = [theme for theme in found if theme.name.casefold() == name.casefold()]
    return next((theme for theme in alike if theme.name == name), alike[0] if alike else None)


def find(cfg: MusicConfig, name: str) -> Theme:
    """
    The theme `name`, which can be used.

    Raises:
        UnknownNameError: If there is none.
        UnusableFileError: If its file is damaged.
    """
    found = themes(cfg)
    theme = named(found, name)
    if theme is None:
        raise UnknownNameError(f"There is no theme '{name}'{nearest(name, [it.name for it in found])}")
    if theme.problem:
        raise UnusableFileError(why_unusable(theme), theme.path.parent)
    return theme


def why_unusable(theme: Theme) -> str:
    """The problem of `theme` as a sentence."""
    return f"The theme '{theme.name}' cannot be used: {theme.problem}."


def chosen(cfg: MusicConfig) -> str:
    """The name of the theme that the settings say."""
    return str(cfg.section("gui").get("theme") or PRESENT)


def kept(cfg: MusicConfig) -> list[str]:
    """The themes whose colours stay as they are, also where they are hard to read."""
    names = cfg.section("gui").get("keep_colours", [])
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []


def keeps(cfg: MusicConfig, name: str) -> bool:
    """Whether the user keeps the colours of the theme `name`."""
    return name.casefold() in map(str.casefold, kept(cfg))


def usable_name(name: str) -> str:
    """`name` as a file can have it on every system. Raises `UsageError` when nothing is left of it."""
    if not (text := words(unicodedata.normalize("NFC", name))):
        raise UsageError("A theme needs a name.")
    return file_title(text)
