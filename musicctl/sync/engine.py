"""
Mirror a source's playlists into the library.

Steps: fetch -> group & de-duplicate -> match existing files -> download missing ->
write each playlist (remote order + preserved pins) -> optionally remove playlists the
source no longer has -> optionally prune unreferenced audio -> save the index.
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.manifest import load_manifest
from ..core.merged import merged_files
from ..core.models import PlaylistEntry
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..platform.files import remove
from ..sinks import Sink
from ..sources.base import FetchRequest, RemoteTrack, Source
from ..ui.planned import Planned, planned
from ..ui.plural import count
from .failures import Failure, FailureLog
from .grouping import group_playlists, is_empty_remotely
from .index import load_index, save_index
from .matching import find_existing, matches, scan_tracks
from .orphans import orphans, used_files
from .plan import playlist_changes
from .state import SyncedPlaylists

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class SyncOptions:
    """Behaviour switches (defaults come from `[sync]`, CLI flags override).

    Attributes:
        sync_delete: Unlink tracks removed remotely from playlist folders.
        remove_deleted_playlists: Delete playlists this source created that no longer exist remotely.
        prune_orphans: Delete audio in `Tracks/` that no playlist references.
        dry_run: Report only.
    """

    sync_delete: bool = True
    remove_deleted_playlists: bool = False
    prune_orphans: bool = False
    dry_run: bool = False

    @classmethod
    def from_config(cls, cfg: MusicConfig, dry_run: bool) -> SyncOptions:
        """Read `[sync]` switches."""
        sync = cfg.section("sync")
        return cls(
            sync_delete=bool(sync.get("sync_delete", True)),
            remove_deleted_playlists=bool(sync.get("remove_deleted_playlists", False)),
            prune_orphans=bool(sync.get("prune_orphans", False)),
            dry_run=dry_run,
        )


@dataclass
class SyncReport:
    """Counters and the playlists written, for logging and `--json`."""

    source: str
    playlists: list[str] = field(default_factory=list)
    unique_tracks: int = 0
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
    """The missing songs: `song`, `why`, `url` of the closest result, `playlist`, `command`, and `skipped` (not tried)."""

    def add_missing(self, failure: Failure, skipped: bool) -> None:
        """List a song that could not be downloaded, now or before."""
        told = {name: getattr(failure, name) for name in ("why", "url", "playlist", "command")}
        self.not_downloaded.append({"song": failure.label, **told, "skipped": skipped})


class SyncEngine:
    """Runs one source's sync against a store."""

    def __init__(
        self,
        cfg: MusicConfig,
        store: PlaylistStore,
        sinks: tuple[Sink, ...],
        source: Source,
        progress: StepProgress = no_progress,
    ) -> None:
        self.progress = progress
        self.cfg = cfg
        self.store = store
        self.sinks = sinks
        self.source = source
        self.merged = merged_files(cfg)
        self.plan: list[Planned] = []
        """What a dry run would change."""
        self._after: dict[str, set[str] | None] = {}  # see `used_files`
        self._to_download: set[str] = set()

    def run(self, request: FetchRequest, options: SyncOptions) -> SyncReport:
        """Perform the sync and return its report."""
        report = SyncReport(source=self.source.name)
        index = load_index(self.cfg.state_dir)
        with tempfile.TemporaryDirectory(prefix="musicctl-sync-") as tmp:
            workdir = Path(tmp)
            tracks = self.source.fetch(self.cfg, request, workdir)
            if not tracks:
                report.fetched_nothing = True
                return report
            playlists, unique = group_playlists(tracks)
            report.unique_tracks = len(unique)
            self._download(unique, index, workdir, request, options, report)

        disk = scan_tracks(self.cfg.tracks_dir, self.merged)
        for name, occurrences in sorted(playlists.items()):
            self._write_playlist(name, occurrences, index, disk, options, report)

        partial = bool(request.queries or request.failed)
        if options.remove_deleted_playlists and partial:
            log.warning("Not every %s playlist was fetched; keeping the others.", self.source.name)
        elif options.remove_deleted_playlists:
            self._remove_deleted(request, report, options)
        if options.prune_orphans:
            self._prune_orphans(index, options, report)
        if not options.dry_run:
            save_index(self.cfg.state_dir, index)
            synced = SyncedPlaylists(self.cfg.state_dir)
            earlier = synced.get(self.source.name) if partial else []
            kept = [n for n in synced.get(self.source.name) if is_empty_remotely(n, request)]
            synced.set(self.source.name, list({*earlier, *kept, *report.playlists}))
        return report

    def _download(
        self,
        unique: dict[str, RemoteTrack],
        index: dict[str, str],
        workdir: Path,
        request: FetchRequest,
        options: SyncOptions,
        report: SyncReport,
    ) -> None:
        tracks_dir = self.cfg.tracks_dir
        disk = scan_tracks(tracks_dir, self.merged)
        missing = [
            t for t in unique.values() if find_existing(t, index, tracks_dir, disk, self.merged) is None
        ]
        failures = FailureLog(self.cfg.state_dir)
        complete = not (request.queries or request.failed)
        failures.forget(self.source.name, unique, {t.source_id for t in missing}, complete)
        if not options.dry_run:
            failures.save()
        to_fetch = self._without_known_failures(missing, failures, report)
        if not to_fetch:
            log.info("All %d unique songs are already present in %s.", report.unique_tracks, tracks_dir)
            return
        log.info("%s to download into %s.", count(len(to_fetch), "new song"), tracks_dir)
        if options.dry_run:
            names = [track.expected_stem for track in to_fetch]
            self._to_download = set(names)
            self.plan += planned(f"download {count(len(names), 'song')}", names)
            return

        tracks_dir.mkdir(parents=True, exist_ok=True)
        before = {p.name for p in tracks_dir.iterdir() if p.is_file()}
        reported = self.source.download(self.cfg, to_fetch, workdir, self.progress)
        new_files = {p.name for p in tracks_dir.iterdir() if p.is_file()} - before
        disk = scan_tracks(tracks_dir, self.merged)
        for track in to_fetch:
            if track.source_id:
                self._record_download(track, index, disk, reported, new_files, failures, report)
        failures.save()

    def _without_known_failures(
        self, missing: list[RemoteTrack], failures: FailureLog, report: SyncReport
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

    def _record_download(
        self,
        track: RemoteTrack,
        index: dict[str, str],
        disk: dict[str, Path],
        reported: list[Path],
        new_files: set[str],
        failures: FailureLog,
        report: SyncReport,
    ) -> None:
        found = find_existing(track, index, self.cfg.tracks_dir, disk, self.merged)
        if found is None:
            found = next((p for p in reported if p.is_file() and matches(track, p.stem)), None)
        if found is None:
            report.failed_downloads += 1
            report.new_failures += 0 if failures.is_known(track.source_id) else 1
            failure = failures.record_failure(track, self.source.name)
            log.warning("Not downloaded: %s", failure.describe())
            report.add_missing(failure, skipped=False)
            return
        failures.record_success(track.source_id)
        index[track.source_id] = found.name
        if found.name in new_files:
            report.downloaded += 1
            report.new_files.append(found.name)

    def _write_playlist(
        self,
        name: str,
        occurrences: list[RemoteTrack],
        index: dict[str, str],
        disk: dict[str, Path],
        options: SyncOptions,
        report: SyncReport,
    ) -> None:
        ordered = sorted(occurrences, key=lambda t: (t.position is None, t.position or 0))
        entries: list[PlaylistEntry] = []
        waiting: list[str] = []
        for track in ordered:
            path = find_existing(track, index, self.cfg.tracks_dir, disk, self.merged)
            if path is not None:
                entries.append(PlaylistEntry(track.duration, track.expected_stem, self._relpath(path)))
            elif track.expected_stem in self._to_download:
                waiting.append(track.expected_stem)
        self.store.insert_pins(entries, load_manifest(self.cfg.state_dir).get(name, []))
        if options.dry_run:
            self.plan += playlist_changes(self.store, name, entries, waiting)
            self._after[name] = {e.filename for e in entries}
        stats = self.store.save(name, entries, dry_run=options.dry_run, prune=options.sync_delete)
        report.links_created += stats.created
        report.links_removed += stats.removed
        report.playlists.append(name)
        log.info("Synced playlist '%s' (%s).", name, count(len(entries), "song"))

    def _relpath(self, path: Path) -> str:
        return self.store.entry_for_path(path)

    def _remove_deleted(self, request: FetchRequest, report: SyncReport, options: SyncOptions) -> None:
        """Delete playlists this source synced before but no longer returns (never other playlists)."""
        current = set(report.playlists)
        for name in SyncedPlaylists(self.cfg.state_dir).get(self.source.name):
            if name in current or not self.store.exists(name):
                continue
            if is_empty_remotely(name, request):
                log.warning("%s: '%s' came back empty; keeping the local copy.", self.source.name, name)
                continue
            if options.dry_run:
                self.plan.append(Planned(f"delete the playlist {name}, as on the service", deletes=True))
                self._after[name] = None
            else:
                log.info("Removing deleted playlist no longer on %s: %s", self.source.name, name)
            self.store.delete(name, dry_run=options.dry_run)
            for sink in self.sinks:
                sink.remove(self.cfg, name, options.dry_run)
            report.playlists_removed.append(name)

    def _prune_orphans(self, index: dict[str, str], options: SyncOptions, report: SyncReport) -> None:
        """Delete audio no playlist references (pins of deleted ones count), and drop their index entries."""
        used = used_files(self.store, self._after)
        found = orphans(self.cfg.tracks_dir, used)
        report.orphans_pruned += len(found)
        if options.dry_run:
            what = f"delete {count(len(found), 'song')} that no playlist uses, for good"
            self.plan += planned(what, [path.name for path in found], deletes=True)
            return
        for path in found:
            log.info("Pruning orphan song: %s", path.name)
            remove(path)
        for sid in [sid for sid, fname in index.items() if fname not in used]:
            index.pop(sid, None)
