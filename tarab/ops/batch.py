"""Downloading and adding many tracks, one row after the other."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from functools import partial
from typing import Any

from ..core.lock import Changing, LibraryBusyError
from ..core.models import TrackResult
from ..core.positions import resolve_insert_index
from ..core.store import PlaylistStore
from ..download import (
    SPOTDL,
    YOUTUBE,
    ProgressCallback,
    YouTubeRefusesError,
    patient,
    refusal,
    resolve_and_download,
    tell_left,
    way_out,
    written_by_others,
)
from ..errors import ProgramMissingError
from ..inputs.batch import BatchItem
from .duplicates import DuplicatePolicy
from .edit import add_track
from .playlists import Wanted, check_targets

log = logging.getLogger("tarab")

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

    `failed` has the rows that were not added: why, and other results to choose from. `left` has those that YouTube
    refused, as rows for another batch.
    """

    items: list[dict[str, Any]] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    left: list[dict[str, Any]] = field(default_factory=list)
    errors: int = 0
    last: dict[tuple[str, str], str] = field(default_factory=dict)
    """The file that was added last, by playlist and what the row says of its position: the next one goes behind it."""
    needs: str = ""
    """A program without which rows failed. A second run then adds only those."""


def add_batch(
    store: PlaylistStore,
    items: Sequence[BatchItem],
    options: BatchOptions,
    progress: RowProgress,
    changing: Changing,
) -> BatchReport:
    """
    Download and add every row; one that fails is logged and counted. One `undo` takes back all rows of a playlist.

    Raises:
        ValueError: If the position for all rows is none. Then nothing is downloaded.
        LibraryBusyError: If somebody else holds the library too long. The rows before that are added.
    """
    store = store.for_one_undo()
    resolve_insert_index(options.position, 0)
    report = BatchReport()
    wanted = Wanted(store, {name for item in items for name in item.playlists or options.playlists})

    @contextmanager
    def adding() -> Iterator[None]:
        with changing():
            wanted.look()
            yield

    with patient():
        for idx, item in enumerate(items, start=1):
            tell = partial(_row_progress, progress, idx, len(items))
            _add_row(store, item, options, tell, idx, report, adding)
    tell_left(len(report.left))
    return report


def _add_row(
    store: PlaylistStore,
    item: BatchItem,
    options: BatchOptions,
    progress: Callable[[str, float, str], None],
    row: int,
    report: BatchReport,
    changing: Changing,
) -> None:
    targets = [store.resolve(name) for name in item.playlists or options.playlists]
    position = item.position or options.position
    if not targets:
        log.error("Row %d skipped: no playlist specified in row or --playlist.", row)
        report.errors += 1
        return
    hint = item.query or f"{item.artist} - {item.title}".strip(" -")
    try:
        resolve_insert_index(position, 0)
        check_targets(store, targets)
        track = _get(store, item, options, partial(progress, hint))
        with changing():
            results = _add_to(store, targets, track, item, options, report)
    except LibraryBusyError:
        raise
    except YouTubeRefusesError:
        report.left.append(asdict(replace(item, playlists=tuple(targets), position=position)))
        return
    except Exception as exc:  # noqa: BLE001
        log.error("Row %d failed (%s): %s", row, hint, exc, extra=way_out(exc, targets[0]))
        report.failed.append({"row": row, **refusal(hint, exc)})
        report.errors += 1
        if isinstance(exc, ProgramMissingError) and options.on_duplicate == "skip":
            report.needs = exc.program
        return
    report.items.append({"row": row, "track": track.path.name, "results": results})


def _get(
    store: PlaylistStore, item: BatchItem, options: BatchOptions, on_progress: ProgressCallback
) -> TrackResult:
    return resolve_and_download(
        store.cfg,
        query=written_by_others(item.query),
        artist=item.artist,
        title=item.title,
        searches=(YOUTUBE,) if options.force_yt else (SPOTDL, YOUTUBE),
        dry_run=options.dry_run,
        on_progress=on_progress,
    )


def _row_progress(progress: RowProgress, row: int, rows: int, hint: str, percent: float, stage: str) -> None:
    progress(((row - 1 + percent / 100.0) / rows) * 100.0, f"{hint}: {stage}", row)


def _add_to(
    store: PlaylistStore,
    playlists: Sequence[str],
    track: TrackResult,
    item: BatchItem,
    options: BatchOptions,
    report: BatchReport,
) -> list[dict[str, Any]]:
    results = []
    for name in playlists:
        status, at = add_track(
            store,
            name,
            track,
            position=item.position or options.position,
            on_duplicate=options.on_duplicate,
            pin=options.pin,
            dry_run=options.dry_run,
            after=report.last.get((name, item.position), ""),
        )
        results.append({"playlist": name, "status": status, "position": at})
        if status in ("added", "moved"):
            report.changed.append(name)
            report.last[name, item.position] = track.path.name
    return results
