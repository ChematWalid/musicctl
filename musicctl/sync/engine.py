"""
Mirror a source's playlists into the library.

Steps: fetch -> group & de-duplicate -> match existing files -> download missing -> lock the
library and look again at what others may have changed meanwhile -> write each playlist (remote order + preserved pins) -> optionally remove playlists the
source no longer has -> optionally prune unreferenced audio -> save the index.
"""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from ..core.bringing import being_brought
from ..core.config import MusicConfig
from ..core.downloading import take_turn
from ..core.lock import Changing
from ..core.manifest import load_manifest
from ..core.merged import merged_files
from ..core.models import PlaylistEntry
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..errors import MusicctlError
from ..ops.library.folders import refuse_missing
from ..platform.files import remove
from ..services.daily_runs import never_pruned
from ..sinks import Sink
from ..sources.base import FetchRequest, RemoteTrack, Source
from ..ui.planned import Planned, planned
from ..ui.plural import count
from .downloads import Downloads
from .failures import FailureLog
from .grouping import group_playlists, is_empty_remotely, still_known
from .index import load_index, save_index
from .matching import Disk, find_existing, scan_tracks
from .missing import SyncReport, with_link, without_known_failures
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
            sync_delete=bool(sync.get("sync_delete", cls.sync_delete)),
            remove_deleted_playlists=bool(sync.get("remove_deleted_playlists", cls.remove_deleted_playlists)),
            prune_orphans=bool(sync.get("prune_orphans", cls.prune_orphans)),
            dry_run=dry_run,
        )


class SyncEngine:
    """Runs one source's sync against a store."""

    def __init__(
        self,
        cfg: MusicConfig,
        store: PlaylistStore,
        sinks: tuple[Sink, ...],
        source: Source,
        progress: StepProgress = no_progress,
        changing: Changing = nullcontext,
    ) -> None:
        """`changing` locks the library, only for the writing. `_after` is what `used_files` takes."""
        self.changing = changing
        self.progress = progress
        self.cfg = cfg
        self.store = store
        self.sinks = sinks
        self.source = source
        self.merged = merged_files(cfg)
        self.plan: list[Planned] = []
        """What a dry run would change."""
        self._after: dict[str, set[str] | None] = {}
        self._to_download: set[str] = set()
        self._at_start: set[str] = set()

    def run(self, request: FetchRequest, options: SyncOptions) -> SyncReport:
        """
        Perform the sync and return its report. Raises `MusicctlError` when the disk of the library is gone.

        It has the turn to download from the start: no two syncs run at once, and nobody else has a song that is
        downloaded and not in a playlist yet.
        """
        refuse_missing(self.cfg, needs_playlists=options.prune_orphans)
        if not options.dry_run:
            take_turn()
        report = SyncReport(source=self.source.name)
        self._at_start = self._names()
        index = load_index(self.cfg.state_dir)
        with tempfile.TemporaryDirectory(prefix="musicctl-sync-") as tmp:
            workdir = Path(tmp)
            fetched = self.source.fetch(self.cfg, request, workdir)
            if not fetched:
                report.fetched_nothing = True
                return report
            tracks = with_link(fetched, self.source.name, self._is_there(index), request, report)
            _, unique = group_playlists(tracks)
            report.unique_tracks = len(unique)
            got = self._download(unique, index, workdir, request, options, report)
        with self.changing():
            self._write(fetched, tracks, got, request, options, report)
        return report

    def _names(self) -> set[str]:
        tracks_dir = self.cfg.tracks_dir
        return {p.name for p in tracks_dir.iterdir() if p.is_file()} if tracks_dir.is_dir() else set()

    def _write(
        self,
        fetched: list[RemoteTrack],
        tracks: list[RemoteTrack],
        got: Downloads,
        request: FetchRequest,
        options: SyncOptions,
        report: SyncReport,
    ) -> None:
        """Bring the playlists in line with `tracks`, in the library as it is now. Its disk may be gone meanwhile."""
        refuse_missing(self.cfg, needs_playlists=options.prune_orphans)
        self.merged = merged_files(self.cfg)
        index = load_index(self.cfg.state_dir)
        disk = scan_tracks(self.cfg.tracks_dir, self.merged)
        got.record(
            self.source.name,
            lambda track: find_existing(track, index, self.cfg.tracks_dir, disk, self.merged),
            self._names() - self._at_start,
            index,
            report,
        )
        synced = SyncedPlaylists(self.cfg.state_dir)
        known = still_known(synced.addresses(self.source.name), fetched, request)
        playlists, _ = group_playlists(tracks, known)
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
            earlier = synced.get(self.source.name) if partial else []
            kept = [n for n in synced.get(self.source.name) if is_empty_remotely(n, request)]
            synced.set(self.source.name, list({*earlier, *kept, *report.playlists}))
            named = {found[0].playlist_url: name for name, found in playlists.items()}
            synced.set_addresses(self.source.name, known | {url: name for url, name in named.items() if url})

    def _is_there(self, index: dict[str, str]) -> Callable[[RemoteTrack], bool]:
        tracks_dir = self.cfg.tracks_dir
        disk = scan_tracks(tracks_dir, self.merged)
        return lambda track: find_existing(track, index, tracks_dir, disk, self.merged) is not None

    def _download(
        self,
        unique: dict[str, RemoteTrack],
        index: dict[str, str],
        workdir: Path,
        request: FetchRequest,
        options: SyncOptions,
        report: SyncReport,
    ) -> Downloads:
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
        to_fetch = without_known_failures(missing, failures, report)
        if not to_fetch:
            log.info("All %d unique songs are already present in %s.", report.unique_tracks, tracks_dir)
            return Downloads([], [], failures)
        log.info("%s to download into %s.", count(len(to_fetch), "new song"), tracks_dir)
        if options.dry_run:
            names = [track.expected_stem for track in to_fetch]
            self._to_download = set(names)
            self.plan += planned(f"download {count(len(names), 'song')}", names)
            return Downloads([], [], failures)

        report.tried = len(to_fetch)
        return Downloads(to_fetch, self.source.download(self.cfg, to_fetch, workdir, self.progress), failures)

    def _write_playlist(
        self,
        name: str,
        occurrences: list[RemoteTrack],
        index: dict[str, str],
        disk: Disk,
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
        """
        Delete audio no playlist references (pins of deleted ones count), and drop their index entries.

        What came during this sync stays, and what a running command brings: somebody may be about to put it into
        a playlist.
        """
        try:
            spared = never_pruned(self.cfg.state_dir, self.store.exists)
        except MusicctlError as exc:
            log.warning("No song is deleted, since any may be of a daily playlist. %s", exc)
            return
        used = used_files(self.store, self._after) | spared | (self._names() - self._at_start)
        unused = orphans(self.cfg.tracks_dir, used)
        used |= being_brought(self.cfg.state_dir)
        found = [path for path in unused if path.name not in used]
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
