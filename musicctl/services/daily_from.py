"""What the daily playlists are based on: `[recommend] daily_from`."""

from __future__ import annotations

import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from ..core.store import PlaylistStore
from ..errors import NothingYetError
from .recommend import SeedSpec, most_played, pick_seeds, resolve_seeds

log = logging.getLogger("musicctl")

MOST_PLAYED = "most played"
KINDS = ("playlist", "artist", "genre")
FORMS = f"{MOST_PLAYED}, {', '.join(f'{kind}:NAME' for kind in KINDS)}"
SEEDS = 5


@dataclass(frozen=True)
class Basis:
    """
    Where the recommendations of a day start.

    Attributes:
        songs: The songs among `seeds`.
        reason: The same for people.
    """

    seeds: list[dict[str, str]]
    songs: tuple[str, ...]
    reason: str


def parse(lines: Sequence[str]) -> SeedSpec:
    """`lines` such as `artist:Juno Reed`. Raises `ValueError` for one that means nothing."""
    found: dict[str, list[str]] = {kind: [] for kind in KINDS}
    for line in lines:
        kind, _, name = line.partition(":")
        if line != MOST_PLAYED:
            if kind not in KINDS or not name.strip():
                raise ValueError(f"{line!r} must be one of: {FORMS}")
            found[kind].append(name.strip())
    return SeedSpec(found["playlist"], [], MOST_PLAYED in lines, found["artist"], found["genre"])


def names_of_artists(seeds: Sequence[str]) -> str:
    """At most three artists of `Artist - Title` texts, as in a sentence ("" without any)."""
    return _listed([seed.partition(" - ")[0].split(",")[0].strip() for seed in seeds])


def _listed(names: Sequence[str]) -> str:
    first = list(dict.fromkeys(names))[:3]
    return " and ".join(filter(None, (", ".join(first[:-1]), *first[-1:])))


def _there(store: PlaylistStore, playlists: Sequence[str]) -> list[str]:
    found = [name for name in map(store.resolve, playlists) if store.exists(name)]
    if len(found) < len(playlists):
        log.warning("Not every playlist of recommend.daily_from is there: %s", ", ".join(playlists))
    return found


def choose(
    store: PlaylistStore, lines: Sequence[str], history_source: str, avoid: Collection[str] = ()
) -> Basis:
    """
    Where to start today, rather not from the songs in `avoid`.

    Raises:
        NothingYetError: If nothing was played yet and there is no playlist either.
    """
    spec = parse(lines)
    playlists = _there(store, spec.playlists)
    if not (playlists or spec.artists or spec.genres):
        return _from_plays(store, history_source, avoid)
    songs = pick_seeds(store, playlists, [], False, SEEDS, history_source, avoid) if playlists else []
    played = most_played(store, SEEDS, history_source, avoid) if spec.history else []
    others = SeedSpec(artists=spec.artists, genres=spec.genres)
    seeds = resolve_seeds(store, others, history_source) if spec.artists or spec.genres else []
    names = [*playlists, *spec.artists, *spec.genres]
    reason = f"Based on {_listed(names)}" + (", and on what you play a lot" if played else "")
    return Basis(seeds + _as_seeds([*songs, *played]), (*songs, *played), reason)


def _from_plays(store: PlaylistStore, history_source: str, avoid: Collection[str]) -> Basis:
    if songs := most_played(store, SEEDS, history_source, avoid):
        return Basis(_as_seeds(songs), tuple(songs), f"Because you play {names_of_artists(songs)} a lot")
    if songs := pick_seeds(store, [], [], False, SEEDS, history_source, avoid):
        reason = f"Based on {names_of_artists(songs)} in your playlists"
        return Basis(_as_seeds(songs), tuple(songs), reason)
    raise NothingYetError(
        "There is nothing to start from yet: play some songs, or put some into a playlist.",
        action="add_songs",
    )


def _as_seeds(songs: Sequence[str]) -> list[dict[str, str]]:
    return [{"kind": "song", "text": song} for song in songs]
