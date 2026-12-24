"""What became of the songs that a sync wanted to download."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..download.patience import YouTubeRefusesError
from ..sources.base import RemoteTrack
from .failures import Failure, FailureLog
from .matching import matches
from .missing import SyncReport, name_unlisted

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class Downloads:
    """The songs that were `wanted`, the files that the source `reported`, and what failed before and now."""

    wanted: list[RemoteTrack]
    reported: list[Path]
    failures: FailureLog

    def record(
        self,
        source: str,
        find: Callable[[RemoteTrack], Path | None],
        new_files: set[str],
        index: dict[str, str],
        report: SyncReport,
    ) -> None:
        """
        Note in the index, the log of failures and the report which songs are in the library now.

        Args:
            find: Gives the file of a song in the library.
            new_files: Names of the files that were not there before.
        """
        for track in self.wanted:
            found = find(track)
            if found is None:
                found = next((p for p in self.reported if p.is_file() and matches(track, p.stem)), None)
            if found is None:
                self._record_missing(track, source, report)
            elif track.source_id:
                self.failures.record_success(track.source_id)
                index[track.source_id] = found.name
                if found.name in new_files:
                    report.downloaded += 1
                    report.new_files.append(found.name)
        if self.wanted:
            self.failures.save()

    def _record_missing(self, track: RemoteTrack, source: str, report: SyncReport) -> None:
        """The failure log has no place for a song without an id, and none for one that YouTube refused."""
        if track.trouble.later:
            track.trouble.why = str(YouTubeRefusesError())
            report.add_missing(Failure.of(track, source), skipped=False, later=True)
            return
        if not track.source_id:
            name_unlisted(track, source, report, skipped=False)
            return
        report.failed_downloads += 1
        report.new_failures += 0 if self.failures.is_known(track.source_id) else 1
        failure = self.failures.record_failure(track, source)
        log.warning("Not downloaded: %s", failure.describe())
        report.add_missing(failure, skipped=False)
