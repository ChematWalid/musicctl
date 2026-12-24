"""Bringing back exactly the songs that went together with a day, and what became of them since."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from ..app import App
from ..core.activity import ActivityLog, Entry
from ..core.config import MusicConfig
from ..core.merged import merged_files, repoint
from ..core.models import PlaylistEntry
from ..errors import UsageError
from ..services import daily_runs
from ..services.recommend import next_available_playlist_name
from . import trash
from .days import REASON
from .trash import Batch

type State = Literal["trash", "back", "gone", ""]

WHY_NOT: dict[State, str] = {
    "back": "These songs are in the library again already.",
    "gone": "These songs were deleted from the trash for good.",
}
"""Why a batch that is not in the trash cannot come back."""


@dataclass(frozen=True)
class Brought:
    """
    What came back.

    Attributes:
        songs_back: The songs that are in the library again.
        taken: Songs that stay in the trash, because the library has another file of that name.
        whole: Whether the playlist is the one that went; else it has only the songs that came back.
    """

    playlist: str
    tracks: int
    songs_back: list[str]
    taken: list[str]
    whole: bool


def _can_come(batch: Batch, tracks_dir: Path) -> list[str]:
    return [
        song
        for song in batch.songs
        if (batch.folder / song).is_file() and not os.path.lexists(tracks_dir / song)
    ]


def _state(cfg: MusicConfig, row: Mapping[str, Any]) -> State:
    """`trash`: it can come back. `back`: it is in the library. `gone`: deleted for good. Empty: not known."""
    wanted = str(row.get("batch", ""))
    batch = trash.find(cfg.state_dir, wanted) if wanted else None
    if batch and (batch.into or _can_come(batch, cfg.tracks_dir)):
        return "trash"
    if not wanted or (not batch and trash.is_there(cfg.state_dir, wanted)):
        return ""
    return "back" if any((cfg.tracks_dir / song).is_file() for song in row["songs"]) else "gone"


def with_states(cfg: MusicConfig, entry: Entry) -> Entry:
    """`entry`, and for the songs that went with a playlist also what became of them until now."""
    rows = [{"batch": "", **row, "state": _state(cfg, row)} for row in entry.removed]
    return replace(entry, removed=rows)


def _why_not(cfg: MusicConfig, wanted: str) -> str:
    """Why the trash has no batch `wanted`, as far as the activity log knows its songs."""
    rows = (row for entry in ActivityLog(cfg.state_dir).entries() for row in entry.removed)
    row = next((row for row in rows if wanted and row.get("batch") == wanted), None)
    state = _state(cfg, row) if row else ""
    return WHY_NOT.get(state, f"The trash has no songs with the ID {wanted!r}.")


def _find(cfg: MusicConfig, wanted: str) -> Batch:
    batch = trash.find(cfg.state_dir, wanted)
    if batch is None or batch.reason != REASON:
        raise UsageError(_why_not(cfg, wanted))
    if not batch.into and not _can_come(batch, cfg.tracks_dir):
        raise UsageError("Nothing can come back: the library has other files with the names of these songs.")
    return batch


def _entries(app: App, batch: Batch, there: set[str]) -> list[PlaylistEntry]:
    """The playlist that went, without songs that are not `there`; if it is not known, the songs of the batch."""
    store = app.store
    if batch.text:
        listed = store.from_here(store.codec.loads(batch.text))
    else:
        paths = [app.cfg.tracks_dir / song for song in batch.songs]
        listed = [PlaylistEntry(0, path.stem, store.entry_for_path(path)) for path in paths]
    taken = set(batch.songs) - there
    entries = repoint([e for e in listed if e.filename not in taken], merged_files(app.cfg))
    return [e for e in entries if e.filename in there or (app.cfg.tracks_dir / e.filename).is_file()]


def bring_batch(app: App, wanted: str, dry_run: bool) -> Brought:
    """
    Put the songs of the batch `wanted` back into the library, for good, and make a playlist of the day.

    No playlist that is there changes. When it breaks off, the same call does the rest, in the same playlist.

    Raises:
        UsageError: If nothing of it can come back; then nothing has changed.
        OSError: If a file cannot be moved.
    """
    cfg = app.cfg
    batch = _find(cfg, wanted)
    day = batch.made_on or batch.at.astimezone().date().isoformat()
    name = batch.into or next_available_playlist_name(app.store, f"Recommendations {day}")
    coming = _can_come(batch, cfg.tracks_dir)
    if dry_run:
        taken = [song for song in batch.songs if (batch.folder / song).is_file() and song not in coming]
        entries = _entries(app, batch, set(batch.songs).difference(taken))
        return Brought(name, len(entries), coming, taken, bool(batch.text))
    trash.write_list(replace(batch, into=name))
    daily_runs.give_to_library(cfg.state_dir, batch.songs)
    done = trash.move_back(batch, cfg.tracks_dir)
    entries = _entries(app, batch, set(batch.songs).difference(done.taken))
    app.store.save(name, entries)
    trash.close(batch, done)
    songs = set(batch.songs)
    return Brought(
        name,
        len(entries),
        [file for file in done.back if file in songs],
        [file for file in done.taken if file in songs],
        bool(batch.text),
    )
