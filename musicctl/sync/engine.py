"""
Mirror a source's playlists into the library.

Steps: fetch -> group & de-duplicate -> match existing files -> download missing ->
write each playlist (remote order + preserved pins) -> optionally remove playlists the
source no longer has -> optionally prune unreferenced audio -> save the index.
"""

from __future__ import annotations

import logging
import re
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..core.config import MusicConfig
from ..core.manifest import load_manifest
from ..core.merged import merged_files
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS, sanitize_filename
from ..core.positions import resolve_insert_index
from ..core.progress import StepProgress, no_progress
from ..core.store import PLAYLIST_FALLBACK_NAME, PlaylistStore
from ..sinks import Sink
from ..sources.base import FetchRequest, RemoteTrack, Source
from .failures import FailureLog
from .index import load_index, save_index
from .matching import find_existing, matches, scan_tracks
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


def group_playlists(tracks: list[RemoteTrack]) -> tuple[dict[str, list[RemoteTrack]], dict[str, RemoteTrack]]:
    """
    Group occurrences by playlist and collect unique tracks.

    Playlists sharing a (file) name but not a URL become `Name`, `Name (2)`, ...

    Returns:
        `(playlist name -> occurrences, unique key -> track)`.
    """
    playlists: dict[str, list[RemoteTrack]] = defaultdict(list)
    url_to_name: dict[str, str] = {}
    name_counts: dict[str, int] = defaultdict(int)
    unique: dict[str, RemoteTrack] = {}
    for track in tracks:
        raw_name = sanitize_filename(track.playlist or "Spotify Playlist", PLAYLIST_FALLBACK_NAME)
        key = track.playlist_url or raw_name
        if key not in url_to_name:
            name_counts[raw_name] += 1
            count = name_counts[raw_name]
            url_to_name[key] = raw_name if count == 1 else f"{raw_name} ({count})"
        playlists[url_to_name[key]].append(track)
        uid = track.source_id or track.url
        if uid and uid not in unique:
            unique[uid] = track
    return dict(playlists), unique


def _is_empty_remotely(name: str, request: FetchRequest) -> bool:
    """Whether local playlist `name` (maybe numbered `(2)`) is one the source reported as having no tracks."""
    empty = {sanitize_filename(n, PLAYLIST_FALLBACK_NAME) for n in request.empty}
    return re.sub(r" \(\d+\)$", "", name) in empty or name in empty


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
            disk = scan_tracks(self.cfg.tracks_dir, self.merged)
            missing = [
                t
                for t in unique.values()
                if find_existing(t, index, self.cfg.tracks_dir, disk, self.merged) is None
            ]
            self._download(missing, index, workdir, options, report)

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
            kept = [n for n in synced.get(self.source.name) if _is_empty_remotely(n, request)]
            synced.set(self.source.name, list({*earlier, *kept, *report.playlists}))
        return report

    def _download(
        self,
        missing: list[RemoteTrack],
        index: dict[str, str],
        workdir: Path,
        options: SyncOptions,
        report: SyncReport,
    ) -> None:
        tracks_dir = self.cfg.tracks_dir
        failures = FailureLog(self.cfg.state_dir)
        to_fetch = [t for t in missing if not (t.source_id and failures.should_skip(t.source_id))]
        report.skipped_known_failures = len(missing) - len(to_fetch)
        if report.skipped_known_failures:
            log.info(
                "Skipping %d track(s) that keep failing (retried weekly).", report.skipped_known_failures
            )
        if not to_fetch:
            log.info("All %d unique tracks are already present in %s.", report.unique_tracks, tracks_dir)
            return
        log.info("%d new track(s) to download into %s.", len(to_fetch), tracks_dir)
        if options.dry_run:
            for track in to_fetch:
                log.info("[dry-run] Would download: %s", track.expected_stem)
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
            failures.record_failure(track.source_id, track.expected_stem)
            log.warning("Track not found after download: %s", track.expected_stem)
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
        for track in ordered:
            path = find_existing(track, index, self.cfg.tracks_dir, disk, self.merged)
            if path is not None:
                entries.append(PlaylistEntry(track.duration, track.expected_stem, self._relpath(path)))
        self._insert_pins(name, entries)
        stats = self.store.save(name, entries, dry_run=options.dry_run, prune=options.sync_delete)
        report.links_created += stats.created
        report.links_removed += stats.removed
        report.playlists.append(name)
        log.info("Synced playlist '%s' (%d tracks).", name, len(entries))

    def _insert_pins(self, name: str, entries: list[PlaylistEntry]) -> None:
        """Merge tracks pinned by musicctl into `entries` at their recorded positions."""
        for pin in load_manifest(self.cfg.state_dir).get(name, []):
            filename = pin.get("file")
            if not filename:
                continue
            path = self.cfg.tracks_dir / filename
            if not path.is_file() or any(e.filename == filename for e in entries):
                continue
            try:
                idx = resolve_insert_index(pin.get("position", "end"), len(entries))
            except ValueError:
                idx = len(entries)
            label = str(pin.get("title") or path.stem)
            entries.insert(idx, PlaylistEntry(int(pin.get("duration") or 0), label, self._relpath(path)))

    def _relpath(self, path: Path) -> str:
        return self.store.entry_for_path(path)

    def _remove_deleted(self, request: FetchRequest, report: SyncReport, options: SyncOptions) -> None:
        """Delete playlists this source synced before but no longer returns (never other playlists)."""
        current = set(report.playlists)
        for name in SyncedPlaylists(self.cfg.state_dir).get(self.source.name):
            if name in current or not self.store.exists(name):
                continue
            if _is_empty_remotely(name, request):
                log.warning("%s: '%s' came back empty; keeping the local copy.", self.source.name, name)
                continue
            log.info(
                "%s deleted playlist no longer on %s: %s",
                "[dry-run] Would remove" if options.dry_run else "Removing",
                self.source.name,
                name,
            )
            self.store.delete(name, dry_run=options.dry_run)
            for sink in self.sinks:
                sink.remove(self.cfg, name, options.dry_run)
            report.playlists_removed.append(name)

    def _prune_orphans(self, index: dict[str, str], options: SyncOptions, report: SyncReport) -> None:
        """Delete audio no playlist references (pins of deleted ones count), and drop their index entries."""
        names = set(self.store.names())
        referenced = {e.filename for name in names for e in self.store.load(name)}
        for name, pins in load_manifest(self.cfg.state_dir).items():
            if name not in names:  # an existing playlist already lists its pins
                referenced |= {str(pin.get("file")) for pin in pins}
        tracks_dir = self.cfg.tracks_dir
        for path in sorted(tracks_dir.iterdir()) if tracks_dir.is_dir() else []:
            if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS and path.name not in referenced:
                log.info(
                    "%s orphan track: %s",
                    "[dry-run] Would prune" if options.dry_run else "Pruning",
                    path.name,
                )
                if not options.dry_run:
                    path.unlink()
                report.orphans_pruned += 1
        if not options.dry_run:
            for sid in [sid for sid, fname in index.items() if fname not in referenced]:
                index.pop(sid, None)
