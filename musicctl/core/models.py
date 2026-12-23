"""Domain value objects shared across layers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PlaylistEntry:
    """One ordered entry in a playlist.

    Attributes:
        duration: Length in whole seconds (0 when unknown).
        label: Display label, usually `Artist - Title`.
        path_str: Path as written in the playlist file (relative to the playlist).
    """

    duration: int
    label: str
    path_str: str

    @property
    def filename(self) -> str:
        """Basename of the referenced audio file (the track's identity in `Tracks/`)."""
        return os.path.basename(self.path_str)  # many times faster than `Path`, for every entry there is


@dataclass(frozen=True)
class TrackResult:
    """An audio file resolved on disk (downloaded or reused)."""

    path: Path
    label: str
    duration: int
    reused: bool = False
