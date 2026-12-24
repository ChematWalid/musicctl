"""Applying a selection of tracks (from a pipeline, stdin or a recommendation) to playlists."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.lock import Changing, LibraryBusyError
from ..core.manifest import unpin_track
from ..core.merged import merged_files
from ..core.models import PlaylistEntry, TrackResult
from ..core.rewriting import rewriting
from ..core.store import PlaylistStore
from ..core.tag_writing import write_cover, write_fields
from ..download import (
    ProgressCallback,
    YouTubeRefusesError,
    patient,
    refusal,
    resolve_and_download,
    tell_left,
    way_out,
    written_by_others,
)
from ..download.probe import probe_audio
from ..errors import MusicctlError
from ..services.suggestions import cover
from ..smart.context import Candidate
from ..ui.progress import ProgressTracker

log = logging.getLogger("musicctl")


def _download(
    store: PlaylistStore, track: Candidate, dry_run: bool, on_progress: ProgressCallback, changing: Changing
) -> TrackResult:
    found = resolve_and_download(
        store.cfg,
        query=written_by_others(track.url or track.label),
        artist=track.artist.split(",")[0].strip(),
        title=track.title,
        dry_run=dry_run,
        on_progress=on_progress,
        seconds=track.duration,
    )
    return (
        found
        if found.reused or dry_run or not track.url
        else _with_details(store.cfg, found, track, changing)
    )


def _with_details(cfg: MusicConfig, found: TrackResult, track: Candidate, changing: Changing) -> TrackResult:
    """
    The new file with all artists, the album and its cover, as far as `track` has them.

    Somebody else may write tags into it already, so the library is locked for that.
    """
    known = {"artist": track.artist, "title": track.title, "album": track.tags.album}
    try:
        image = cover(track.picture) if track.picture else None
        with changing(), rewriting(found.path, cfg.playlists_dir) as copy:
            write_fields(copy, {name: [value] for name, value in known.items() if value})
        if image:
            with changing(), rewriting(found.path, cfg.playlists_dir) as copy:
                write_cover(copy, image)
    except LibraryBusyError as exc:
        log.warning("“%s” has no album or cover: %s", found.path.stem, exc)
    except MusicctlError as exc:
        log.debug("%s: %s", found.path.name, exc)
    return replace(found, label=probe_audio(found.path)[0])


def localize(
    store: PlaylistStore,
    tracks: list[Candidate],
    dry_run: bool,
    tracker: ProgressTracker,
    changing: Changing,
    playlist: str = "",
) -> tuple[list[PlaylistEntry], list[dict[str, Any]]]:
    """
    Playlist entries for `tracks`, downloading those that are not in the library yet.

    A track with a `url` is exactly that song; others are searched for by their names. `playlist` is where they go,
    for the message about one that is not found. Downloaded tracks get their `filename` filled in (not in dry runs).

    Returns:
        `(entries in order, those that were not downloaded as in `refusal`)`.
    """
    entries: list[PlaylistEntry] = []
    refused: list[dict[str, Any]] = []
    with patient():
        for idx, track in enumerate(tracks):

            def on_progress(pct: float, stage: str, _idx: int = idx, _label: str = track.label) -> None:
                tracker.update((_idx + pct / 100) / len(tracks) * 100, f"{_label}: {stage}", _idx + 1)

            if track.filename:
                path = store.cfg.tracks_dir / track.filename
                entries.append(store.entry_for(TrackResult(path, track.label, track.duration, reused=True)))
                continue
            try:
                found = _download(store, track, dry_run, on_progress, changing)
            except LibraryBusyError:
                raise
            except Exception as exc:  # noqa: BLE001
                if not isinstance(exc, YouTubeRefusesError):
                    log.warning("Failed to download '%s': %s", track.label, exc, extra=way_out(exc, playlist))
                refused.append({**refusal(track.label, exc), "playlist": playlist})
                continue
            if not dry_run:
                track.filename = found.path.name
            entries.append(store.entry_for(found))
    counts = counted(refused)
    tell_left(counts["left"])
    tracker.finish(detail=f"{len(entries)} ready, {counts['failed']} failed")
    return entries, refused


def still_there(store: PlaylistStore, entries: Iterable[PlaylistEntry]) -> list[PlaylistEntry]:
    """
    `entries` as they are now, for who has just locked the library: others could change it during the downloads.

    One whose file was merged into another leads to that one; one that was deleted is left out, with a warning.
    """
    tracks_dir, merged = store.cfg.tracks_dir, merged_files(store.cfg)
    found = []
    for entry in entries:
        path = tracks_dir / merged.get(entry.filename, entry.filename)
        if (tracks_dir / entry.filename).is_file():
            found.append(entry)
        elif path.is_file():
            found.append(replace(entry, path_str=store.entry_for_path(path)))
        else:
            log.warning("“%s” is left out: its file was deleted meanwhile.", entry.label)
    return found


def counted(refused: list[dict[str, Any]]) -> dict[str, Any]:
    """For `--json`: the songs that `localize` did not download, how many failed, and how many YouTube left for later."""
    left = sum(song["later"] for song in refused)
    return {"failed": len(refused) - left, "left": left, "not_downloaded": refused}


def remove_files(
    store: PlaylistStore, playlist: str, filenames: Iterable[str], dry_run: bool = False
) -> list[str]:
    """
    Remove every entry of `playlist` whose file is in `filenames`, and unpin them. Returns the files removed.

    The playlist is saved before unpinning: its snapshot keeps the pins.
    """
    name = store.resolve(playlist)
    entries = store.load_required(name)
    wanted = set(filenames)
    removed = [e.filename for e in entries if e.filename in wanted]
    if removed and not dry_run:
        store.save(name, [e for e in entries if e.filename not in wanted])
        for filename in dict.fromkeys(removed):
            unpin_track(store.cfg.state_dir, name, filename)
    return removed


def absolute_entries(store: PlaylistStore, tracks: list[Candidate]) -> list[PlaylistEntry]:
    """Entries with absolute paths for the tracks that exist in the library."""
    root = Path(store.cfg.tracks_dir)
    return [PlaylistEntry(t.duration, t.label, str(root / t.filename)) for t in tracks if t.filename]
