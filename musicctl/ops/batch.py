"""Downloading and adding many tracks, one row after the other."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from functools import partial
from typing import Any

from ..core.models import TrackResult
from ..core.store import PlaylistStore
from ..download import SPOTDL, YOUTUBE, NoSameSongError, resolve_and_download, way_out
from ..inputs.batch import BatchItem
from .duplicates import DuplicatePolicy
from .edit import add_track

log = logging.getLogger("musicctl")

type RowProgress = Callable[[float, str, int], None]
"""Called as `progress(percent of all rows, detail, row)`."""


@dataclass(frozen=True)
class BatchOptions:
    """What holds for rows that do not say it themselves, and for all.

    Attributes:
        playlists: For rows without a playlist.
        position: For rows without a position.
    """

    playlists: Sequence[str]
    position: str
    on_duplicate: DuplicatePolicy
    force_yt: bool = False
    pin: bool = True
    dry_run: bool = False


@dataclass
class BatchReport:
    """
    Outcome by row; `changed` names the playlists that got a track.

    `failed` has the rows that were not downloaded: why, and other results to choose from.
    """

    items: list[dict[str, Any]] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    errors: int = 0


def add_batch(
    store: PlaylistStore, items: Sequence[BatchItem], options: BatchOptions, progress: RowProgress
) -> BatchReport:
    """Download and add every row; one that fails is logged and counted."""
    report = BatchReport()
    for idx, item in enumerate(items, start=1):
        targets = item.playlists or options.playlists
        if not targets:
            log.error("Row %d skipped: no playlist specified in row or --playlist.", idx)
            report.errors += 1
            continue
        hint = item.query or f"{item.artist} - {item.title}".strip(" -")
        try:
            track = resolve_and_download(
                store.cfg,
                query=item.query,
                artist=item.artist,
                title=item.title,
                searches=(YOUTUBE,) if options.force_yt else (SPOTDL, YOUTUBE),
                dry_run=options.dry_run,
                on_progress=partial(_row_progress, progress, idx, len(items), hint),
            )
        except Exception as exc:  # noqa: BLE001 - one failed row must not abort the batch; logged + counted
            log.error("Row %d failed (%s): %s%s", idx, hint, exc, way_out(exc, targets[0]))
            choices = [asdict(choice) for choice in exc.choices] if isinstance(exc, NoSameSongError) else []
            report.failed.append({"row": idx, "song": hint, "why": str(exc), "choices": choices})
            report.errors += 1
            continue
        results = _add_to(store, targets, track, item.position or options.position, options, report.changed)
        report.items.append({"row": idx, "track": track.path.name, "results": results})
    return report


def _row_progress(progress: RowProgress, row: int, rows: int, hint: str, percent: float, stage: str) -> None:
    progress(((row - 1 + percent / 100.0) / rows) * 100.0, f"{hint}: {stage}", row)


def _add_to(
    store: PlaylistStore,
    playlists: Sequence[str],
    track: TrackResult,
    position: str,
    options: BatchOptions,
    changed: list[str],
) -> list[dict[str, Any]]:
    results = []
    for name in playlists:
        status, at = add_track(
            store,
            name,
            track,
            position=position,
            on_duplicate=options.on_duplicate,
            pin=options.pin,
            dry_run=options.dry_run,
        )
        results.append({"playlist": name, "status": status, "position": at})
        if status in ("added", "moved"):
            changed.append(name)
    return results
