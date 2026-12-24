"""What recommendations start from: what was asked for, else what the user plays, likes or has in playlists."""

from __future__ import annotations

import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from ..core.liked import liked_files, liked_name
from ..core.store import PlaylistStore
from ..errors import NothingYetError
from ..history import DEFAULT, HISTORY
from ..history.base import Play
from ..history.stats import analyze
from .taste import taste

SEEDS = 5
SONGS_PER_SEED = 8
"""After each so many different songs that were played, one more of `SEEDS` is a song, and no longer what the user said."""
NOTHING = "There is nothing to start from yet. Say what you like, or play some music."


@dataclass(frozen=True)
class SeedSpec:
    """What recommendations are based on; without any of these, the listening history.

    Attributes:
        artists: Artist radios (the artist and similar ones).
        genres / tags: Tracks of YouTube Music playlists found for the genre, mood or theme.
    """

    playlists: list[str] = field(default_factory=list)
    songs: list[str] = field(default_factory=list)
    history: bool = False
    artists: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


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


def resolve_seeds(store: PlaylistStore, spec: SeedSpec, history_source: str) -> list[dict[str, str]]:
    """`{"kind": "song" | "artist" | "theme", "text"}` seeds for the YouTube Music helper."""
    seeds = [{"kind": "artist", "text": a} for a in spec.artists]
    seeds += [{"kind": "theme", "text": t} for t in (*spec.genres, *spec.tags)]
    if spec.songs or spec.playlists:
        songs = pick_seeds(store, spec.playlists, spec.songs, spec.history, history_source=history_source)
        seeds += as_seeds(songs)
    elif spec.history or not seeds:
        seeds += start(store, history_source).seeds
    return seeds


def start(store: PlaylistStore, history_source: str, avoid: Collection[str] = ()) -> Basis:
    """
    Where to start when nothing is asked for, rather not from the songs in `avoid`.

    What the user likes makes room for what they play, step by step; the playlists count only without both.

    Raises:
        NothingYetError: If there is none of them.
    """
    plays = HISTORY.get(history_source).plays(store.cfg)
    heard = len({play.label for play in plays if play.title})
    room = max(0, SEEDS - -(-heard // SONGS_PER_SEED))
    likes = taste(store.cfg).seeds()
    likes = random.sample(likes, min(room, len(likes)))
    if songs := _most_played(plays, SEEDS - len(likes), avoid):
        why = because([seed["text"] for seed in likes], songs)
    elif likes:
        why = because([seed["text"] for seed in likes], [])
    elif songs := _from_own_playlists(store, SEEDS, avoid):
        why = f"Based on {names_of_artists(songs)} in your playlists"
    else:
        raise NothingYetError(NOTHING, action="choose_taste")
    return Basis(likes + as_seeds(songs), tuple(songs), why)


def because(likes: Sequence[str], played: Sequence[str]) -> str:
    """Why songs are recommended, by what the user likes and the songs that they play ("" without both)."""
    like, play = listed(likes), names_of_artists(played)
    if like and play:
        return f"Because you like {like}, and play {play} a lot"
    return f"Because you like {like}" if like else f"Because you play {play} a lot" if play else ""


def as_seeds(songs: Sequence[str]) -> list[dict[str, str]]:
    """Songs as `resolve_seeds` gives them."""
    return [{"kind": "song", "text": song} for song in songs]


def names_of_artists(seeds: Sequence[str]) -> str:
    """At most three artists of `Artist - Title` texts, as in a sentence ("" without any)."""
    return listed([seed.partition(" - ")[0].split(",")[0].strip() for seed in seeds])


def listed(names: Sequence[str]) -> str:
    """At most three of `names`, as in a sentence."""
    first = list(dict.fromkeys(names))[:3]
    return " and ".join(filter(None, (", ".join(first[:-1]), *first[-1:])))


def most_played(
    store: PlaylistStore, count: int, history_source: str, avoid: Collection[str] = ()
) -> list[str]:
    """
    Some of the songs that are played most; those in `avoid` only when there are no others.

    The most played ones, and a little chance for variety.
    """
    return _most_played(HISTORY.get(history_source).plays(store.cfg), count, avoid)


def _most_played(plays: list[Play], count: int, avoid: Collection[str]) -> list[str]:
    top = _others([t for t, _ in analyze(plays, top_n=count * 3).top_tracks], avoid)
    head = top[: max(2, count // 2)]
    rest = top[len(head) :]
    random.shuffle(rest)
    return (head + rest)[:count]


def _others(songs: list[str], avoid: Collection[str]) -> list[str]:
    return [song for song in songs if song not in avoid] or songs


def pick_seeds(
    store: PlaylistStore,
    from_playlists: list[str],
    explicit_seeds: list[str],
    from_history: bool,
    max_seeds: int = 5,
    history_source: str = DEFAULT,
    avoid: Collection[str] = (),
) -> list[str]:
    """
    Select seed track labels from explicit args, playlists, or the history, rather not from `avoid`.

    Without plays: the liked songs, else any of the playlists.
    """
    if explicit_seeds:
        return explicit_seeds[:max_seeds]

    candidates: list[str] = []
    if from_playlists:
        for pl in from_playlists:
            entries = store.load(store.resolve(pl))
            candidates.extend(e.label for e in entries if e.label)
        if candidates:
            random.shuffle(candidates)
            return list(dict.fromkeys(candidates))[:max_seeds]

    if (from_history or not from_playlists) and (
        played := most_played(store, max_seeds, history_source, avoid)
    ):
        return played
    return _from_own_playlists(store, max_seeds, avoid)


def _from_own_playlists(store: PlaylistStore, count: int, avoid: Collection[str]) -> list[str]:
    candidates: list[str] = []
    for name in [liked_name(store)] if liked_files(store) else store.names():
        if "Recommendation" in name:
            continue
        entries = store.load(name)
        candidates.extend(e.label for e in entries if e.label)
    candidates = _others(list(dict.fromkeys(candidates)), avoid)
    random.shuffle(candidates)
    return candidates[:count]
