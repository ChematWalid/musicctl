"""What the trash takes, and emptying it. Only the user does that: nothing brings the songs back."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...core.config import MusicConfig
from ...platform.drives import same_drive
from ..trash import DIRNAME, batches, empty, size_of, songs_in

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class TrashState:
    """
    What is in the trash.

    Attributes:
        same_disk: Whether to empty it makes room for songs.
    """

    folder: str
    songs: int
    size: int
    same_disk: bool


@dataclass
class Cleared:
    """What was deleted, or would be, and the folders that could not be."""

    songs: list[str] = field(default_factory=list)
    size: int = 0
    failed: list[str] = field(default_factory=list)


def look(cfg: MusicConfig) -> TrashState:
    """How much the trash has that `clear` deletes."""
    found = clear(cfg, dry_run=True)
    same = cfg.tracks_dir.is_dir() and same_drive(cfg.state_dir, cfg.tracks_dir)
    return TrashState(str(cfg.state_dir / DIRNAME), len(found.songs), found.size, same)


def clear(cfg: MusicConfig, dry_run: bool = False) -> Cleared:
    """Delete for good what is in the trash. What has no list of musicctl stays."""
    done = Cleared()
    for batch in reversed(list(batches(cfg.state_dir))):
        songs, size = songs_in(batch), size_of(batch)
        try:
            if not dry_run:
                empty(batch)
        except OSError as exc:
            log.error("%s could not be emptied: %s", batch.folder, exc)
            done.failed.append(str(batch.folder))
            continue
        done.songs += songs
        done.size += size
    return done
