"""Play counts: top tracks/artists and per-library-file counts (used by smart playlists)."""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS, normalize_key
from .base import Play


@dataclass(frozen=True)
class HistoryStats:
    """Aggregates over a list of plays."""

    total_plays: int
    top_tracks: list[tuple[str, int]]
    top_artists: list[tuple[str, int]]


def analyze(plays: list[Play], top_n: int = 10) -> HistoryStats:
    """Most played tracks (by label) and artists (each credited artist counts)."""
    tracks: Counter[str] = Counter()
    artists: Counter[str] = Counter()
    for play in plays:
        if not play.title:
            continue
        tracks[play.label] += 1
        for artist in play.artist.split(","):
            if artist.strip():
                artists[artist.strip()] += 1
    return HistoryStats(len(plays), tracks.most_common(top_n), artists.most_common(top_n))


@dataclass(frozen=True)
class FilePlays:
    """Play history of one library file."""

    count: int
    last_played: datetime


def played_files(
    plays: list[Play], tracks_dir: Path, merged: Mapping[str, str] | None = None
) -> list[str | None]:
    """
    The filename in `tracks_dir` of each play: by path when the player recorded one,
    otherwise by normalised `Artist - Title` against file stems (None when not in the library).
    Plays of a duplicate in `merged` count for the file that replaced it.
    """
    merged = merged or {}
    there = (
        set(os.listdir(tracks_dir)) if tracks_dir.is_dir() else set()
    )  # asking for each file takes far longer
    by_key = {normalize_key(Path(old).stem): kept for old, kept in merged.items()}
    for file in there:
        stem, suffix = os.path.splitext(file)
        if suffix.lower() in AUDIO_EXTENSIONS:
            by_key[normalize_key(stem)] = file
    names: list[str | None] = []
    for play in plays:
        played = os.path.basename(play.path)
        played = merged.get(played, played)
        names.append(played if played in there else by_key.get(normalize_key(play.label)))
    return names


def files_of_labels(
    labels: list[str], plays: list[Play], tracks_dir: Path, merged: Mapping[str, str] | None = None
) -> list[str | None]:
    """The library file of each played `Artist - Title` (None when there is none)."""
    first = {play.label: play for play in plays}
    return played_files([first[label] for label in labels], tracks_dir, merged)


def plays_by_file(
    plays: list[Play], tracks_dir: Path, merged: Mapping[str, str] | None = None
) -> dict[str, FilePlays]:
    """Play count and last play of every library file that was played."""
    return count_plays(plays, played_files(plays, tracks_dir, merged))


def count_plays(plays: Iterable[Play], files: Iterable[str | None]) -> dict[str, FilePlays]:
    """The same for plays whose files are known."""
    counts: Counter[str] = Counter()
    last: dict[str, datetime] = {}
    for play, name in zip(plays, files, strict=True):
        if name is None:
            continue
        counts[name] += 1
        last[name] = max(last.get(name, play.played_at), play.played_at)
    return {name: FilePlays(counts[name], last[name]) for name in counts}
