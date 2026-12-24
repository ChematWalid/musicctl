"""What a sync reports, and the songs that it could not download: each is named with the reason."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..core.service_names import NAMES
from ..sources.base import FetchRequest, RemoteTrack
from .failures import Failure, FailureLog

log = logging.getLogger("musicctl")


@dataclass
class SyncReport:
    """Counters and the playlists written, for logging and `--json`."""

    source: str
    playlists: list[str] = field(default_factory=list)
    unique_tracks: int = 0
    tried: int = 0
    downloaded: int = 0
    failed_downloads: int = 0
    new_failures: int = 0
    skipped_known_failures: int = 0
    links_created: int = 0
    links_removed: int = 0
    playlists_removed: list[str] = field(default_factory=list)
    orphans_pruned: int = 0
    fetched_nothing: bool = False
    new_files: list[str] = field(default_factory=list)
    not_downloaded: list[dict[str, Any]] = field(default_factory=list)
    """The missing songs: `Failure.told()`, `skipped` (not tried), and `later` (YouTube refused this computer)."""

    @property
    def lost(self) -> int:
        """How many of the `tried` songs could not be downloaded."""
        return sum(not song["skipped"] and not song["later"] for song in self.not_downloaded)

    @property
    def left(self) -> int:
        """How many songs the next sync tries again, since YouTube refused this computer."""
        return sum(song["later"] for song in self.not_downloaded)

    def add_missing(self, failure: Failure, skipped: bool, later: bool = False) -> None:
        """List a song that could not be downloaded, now or before."""
        self.not_downloaded.append({**failure.told(), "skipped": skipped, "later": later})


def name_unlisted(track: RemoteTrack, source: str, report: SyncReport, skipped: bool) -> None:
    """Name a missing song that the failure log cannot have: it has no id."""
    failure = Failure.of(track, source)
    log.log(logging.INFO if skipped else logging.WARNING, "Not downloaded: %s", failure.describe())
    report.add_missing(failure, skipped)


def with_link(
    tracks: list[RemoteTrack],
    source: str,
    is_there: Callable[[RemoteTrack], bool],
    request: FetchRequest,
    report: SyncReport,
) -> list[RemoteTrack]:
    """
    `tracks` without those that nothing can download and that are not in the library: these are named.

    A song counts once, though several playlists may have it. A playlist without songs is there all the same,
    so its copy here stays.
    """
    kept, lost = [], {}
    for track in tracks:
        if track.source_id or track.url or is_there(track):
            kept.append(track)
        else:
            lost[track.expected_stem] = track
            request.empty.append(track.playlist)
    for track in lost.values():
        track.trouble.why = f"{NAMES.get(source, source)} has no link for it, perhaps a file of your own"
        name_unlisted(track, source, report, skipped=True)
    return kept


def without_known_failures(
    missing: list[RemoteTrack], failures: FailureLog, report: SyncReport
) -> list[RemoteTrack]:
    """The songs to try now. The others are named, with why they are missing."""
    to_fetch = []
    for track in missing:
        if track.source_id and failures.should_skip(track.source_id):
            failure = failures.items[track.source_id]
            log.info("Still missing, tried again weekly: %s", failure.describe())
            report.add_missing(failure, skipped=True)
        else:
            to_fetch.append(track)
    report.skipped_known_failures = len(missing) - len(to_fetch)
    return to_fetch
