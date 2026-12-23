"""Which playlist holds the songs that the user likes, and what is in it."""

from __future__ import annotations

from .store import PlaylistStore

SETTING = ("library", "liked")
KNOWN = ("Liked", "Liked Songs", "Favourites")
"""The name for a new one, then those that a service or the user may have given it."""


def chosen_name(store: PlaylistStore) -> str:
    """The playlist that `[library] liked` names ("" when nothing is set)."""
    name = str(store.cfg.section(SETTING[0]).get(SETTING[1]) or "")
    return store.resolve(name) if name else ""


def liked_name(store: PlaylistStore) -> str:
    """The playlist of liked songs, which may not exist yet: the chosen one, else the first of `KNOWN`."""
    existing = (name for name in map(store.resolve, KNOWN) if store.exists(name))
    return chosen_name(store) or next(existing, KNOWN[0])


def liked_files(store: PlaylistStore) -> frozenset[str]:
    """Names of the liked files in `Tracks/`."""
    return frozenset(entry.filename for entry in store.load(liked_name(store)))
