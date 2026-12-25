"""What the daily playlists are based on: `[recommend] daily_from`."""

from __future__ import annotations

import logging
from collections.abc import Collection, Sequence

from ..core.store import PlaylistStore
from .seed_spec import SeedSpec, parse
from .seeds import SEEDS, Basis, as_seeds, listed, most_played, pick_seeds, resolve_seeds, start

log = logging.getLogger("musicctl")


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
        NothingYetError: If there is nothing at all, see `seeds.start`.
    """
    spec = parse(lines)
    playlists = _there(store, spec.playlists)
    if not (playlists or spec.artists or spec.genres):
        return start(store, history_source, avoid)
    songs = pick_seeds(store, playlists, [], False, SEEDS, history_source, avoid) if playlists else []
    played = most_played(store, SEEDS, history_source, avoid) if spec.history else []
    others = SeedSpec(artists=spec.artists, genres=spec.genres)
    seeds = resolve_seeds(store, others, history_source) if spec.artists or spec.genres else []
    names = [*playlists, *spec.artists, *spec.genres]
    reason = f"Based on {listed(names)}" + (", and on what you play a lot" if played else "")
    return Basis(seeds + as_seeds([*songs, *played]), (*songs, *played), reason)
