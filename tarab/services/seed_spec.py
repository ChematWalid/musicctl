"""What recommendations are based on, and the form of it in the setting `[recommend] daily_from`."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

MOST_PLAYED = "most played"
KINDS = ("playlist", "artist", "genre")
FORMS = f"{MOST_PLAYED}, {', '.join(f'{kind}:NAME' for kind in KINDS)}"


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
