"""Turning tracks described by a playlist file into files in `Tracks/`."""

from __future__ import annotations

import filecmp
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Any

from ..core.config import MusicConfig
from ..core.downloading import keep_song
from ..core.fsutil import file_named, leads_to, on_another_computer
from ..core.lock import LibraryBusyError
from ..core.merged import merged_files
from ..core.models import TrackResult
from ..core.naming import AUDIO_EXTENSIONS
from ..download import (
    SPOTDL,
    YOUTUBE,
    ProgressCallback,
    YouTubeRefusesError,
    refusal,
    resolve_and_download,
    way_out,
)
from ..download.local import find_existing_in_tracks
from ..download.probe import probe_audio
from ..download.providers import provider_for
from ..download.resolver import into_library
from ..errors import ProgramMissingError, UsageError
from ..formats.base import TrackRef
from ..formats.uri import from_uri

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class ImportOptions:
    """How unresolved tracks are handled.

    Attributes:
        download: Download tracks that are not in the library.
        force_yt: Use yt-dlp search instead of spotDL for text searches.
        dry_run: Never copy or download.
        playlist: Where the songs go, for the message about one that is not found.
        named_by_user: The user typed the files, and no playlist has them that somebody else may have written.
    """

    download: bool = True
    force_yt: bool = False
    dry_run: bool = False
    playlist: str = ""
    named_by_user: bool = False


@dataclass
class ImportReport:
    """Per-file outcome counts. `failed` has why a download did not work, and `needs` the program it lacked, as in `batch`."""

    in_library: int = 0
    copied: int = 0
    downloaded: int = 0
    unresolved: list[str] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    needs: str = ""


def _local_file(ref: TrackRef, base_dir: Path, named_by_user: bool = False) -> Path | None:
    """The song on this computer that `ref` names: None for any other file, and for what is not to be asked for."""
    if not ref.location or "://" in ref.location:
        return None
    path = Path(os.path.expanduser(from_uri(ref.location)))
    if path.suffix.lower() not in AUDIO_EXTENSIONS or (on_another_computer(path) and not named_by_user):
        return None
    there = file_named(path if path.is_absolute() else base_dir / path)
    return there if there and leads_to(there, AUDIO_EXTENSIONS) else None


def _result(path: Path, ref: TrackRef, reused: bool) -> TrackResult:
    """Prefer the playlist's own metadata; probe the file only when it has none."""
    if ref.title and ref.duration:
        return TrackResult(path=path, label=ref.label, duration=ref.duration, reused=reused)
    label, duration = probe_audio(path)
    return TrackResult(path=path, label=label, duration=ref.duration or duration, reused=reused)


def find_in_library(cfg: MusicConfig, ref: TrackRef, local: Path | None) -> Path | None:
    """Library file for `ref`: the file `local` that it names, a same-named file, or an artist+title match."""
    if local is not None and local.resolve().parent == cfg.tracks_dir:
        return local.resolve()
    name = PurePath(from_uri(ref.location)).name if ref.location and "://" not in ref.location else ""
    name = merged_files(cfg).get(name, name)
    same_name = cfg.tracks_dir / name
    if name and file_named(same_name) and (local is None or filecmp.cmp(local, same_name, shallow=False)):
        return same_name
    if ref.title and (ref.artist or local is None):
        return find_existing_in_tracks(
            cfg.tracks_dir, ref.artist.split(",")[0].strip(), ref.title, merged_files(cfg)
        )
    return None


def _download(
    cfg: MusicConfig,
    ref: TrackRef,
    options: ImportOptions,
    report: ImportReport,
    on_progress: ProgressCallback | None,
) -> TrackResult | None:
    """The track from its URL, or found by artist and title (None: not wanted, not known, or it failed)."""
    url = ref.location if "://" in ref.location and provider_for(ref.location) else ""
    if not options.download or not (url or ref.title):
        return None
    try:
        return resolve_and_download(
            cfg,
            query=url,
            artist=ref.artist.split(",")[0].strip(),
            title=ref.title,
            searches=(YOUTUBE,) if options.force_yt else (SPOTDL, YOUTUBE),
            dry_run=options.dry_run,
            on_progress=on_progress,
            seconds=ref.duration,
        )
    except LibraryBusyError:
        raise
    except Exception as exc:  # noqa: BLE001
        if not isinstance(exc, YouTubeRefusesError):
            log.warning("Could not download '%s': %s", ref.label, exc, extra=way_out(exc, options.playlist))
        report.failed.append(refusal(ref.label, exc))
        if isinstance(exc, ProgramMissingError):
            report.needs = exc.program
        return None


def resolve_ref(
    cfg: MusicConfig,
    ref: TrackRef,
    base_dir: Path,
    options: ImportOptions,
    report: ImportReport,
    on_progress: ProgressCallback | None = None,
) -> TrackResult | None:
    """
    Resolve one track: already in the library, a local file outside it (copied in),
    or a download (URL provider or artist/title search). Updates `report`.

    A local file stays unresolved when another song has its name.
    """
    local = _local_file(ref, base_dir, options.named_by_user)
    found = find_in_library(cfg, ref, local)
    if found is not None:
        report.in_library += 1
        if not options.dry_run:
            keep_song(found.name)
        return _result(found, ref, reused=True)

    if local is not None:
        try:
            target = into_library(cfg, local, options.dry_run)
        except UsageError as exc:
            log.warning("%s", exc)
            report.unresolved.append(ref.label or ref.location)
            return None
        report.copied += 1
        return _result(local if options.dry_run else target, ref, reused=True)

    track = _download(cfg, ref, options, report, on_progress)
    if track is not None:
        report.downloaded += 0 if track.reused else 1
        return track
    report.unresolved.append(ref.label or ref.location)
    return None
