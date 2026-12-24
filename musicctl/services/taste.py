"""What the user likes, as they said it: `[recommend] genres` and `artists`."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..core.config import MusicConfig, resolve_config_path
from ..core.toml import set_key
from ..errors import SettingError
from ..ops.config_file import rewrite
from ..smart.context import EvalContext
from .names import names_of

GENRES = (
    *("Pop", "Rock", "Hip-Hop", "R&B", "Electronic", "Indie", "Jazz", "Classical", "Metal", "Folk"),
    *("Country", "Soul", "Funk", "Blues", "Punk", "Reggae", "Latin", "Afrobeats", "K-Pop", "Arabic"),
)
"""Offered to everybody; any other name can be typed."""
MOST_OFFERED = 12
"""Genres, and artists, of the library that are offered."""


@dataclass(frozen=True)
class Taste:
    """Names, as the user wrote them."""

    genres: tuple[str, ...] = ()
    artists: tuple[str, ...] = ()

    def seeds(self) -> list[dict[str, str]]:
        """Where `recommend` starts with them."""
        return [{"kind": "theme", "text": genre} for genre in self.genres] + [
            {"kind": "artist", "text": artist} for artist in self.artists
        ]


def _names(cfg: MusicConfig, key: str) -> tuple[str, ...]:
    value = cfg.section("recommend").get(key, [])
    if not isinstance(value, list) or not all(isinstance(name, str) for name in value):
        raise SettingError(f"recommend.{key}", "must be a list of names")
    return tuple(dict.fromkeys(filter(None, map(str.strip, value))))


def taste(cfg: MusicConfig) -> Taste:
    """What the config says. Raises `SettingError` for a value that means nothing."""
    return Taste(_names(cfg, "genres"), _names(cfg, "artists"))


def change(ctx: EvalContext, key: str, names: Iterable[str]) -> MusicConfig:
    """Replace the `genres` or the `artists`. A name counts once, as it is offered, else as it is written first."""
    known = {name.casefold(): name for name in offered(ctx)[f"known_{key}"]}
    once: dict[str, str] = {}
    for name in names:
        once.setdefault(name.casefold(), known.get(name.casefold(), name))
    path = ctx.cfg.path or resolve_config_path()
    return rewrite(ctx.cfg, path, lambda text: set_key(text, ("recommend", key), list(once.values())))


def offered(ctx: EvalContext) -> dict[str, Any]:
    """What is chosen, and what can be: what the library has most of comes first."""
    chosen = taste(ctx.cfg)
    genres = Counter(tags.genre for tags in ctx.tags.values() if tags.genre)
    own = {genre.casefold(): genre for genre, _ in genres.most_common(MOST_OFFERED)}
    artists = sorted(names_of(ctx).artists, key=lambda it: -it.tracks)
    return {
        "genres": list(chosen.genres),
        "artists": list(chosen.artists),
        "known_genres": [*own.values(), *(genre for genre in GENRES if genre.casefold() not in own)],
        "known_artists": [it.name for it in artists[:MOST_OFFERED]],
    }
