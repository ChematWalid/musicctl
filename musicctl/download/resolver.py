"""Track resolution chain: local file -> existing in Tracks/ -> URL provider -> text search."""

from __future__ import annotations

import filecmp
import logging
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import link_or_copy
from ..core.merged import merged_files
from ..core.models import TrackResult
from ..errors import UsageError
from .local import find_existing_in_tracks
from .probe import probe_audio
from .progress import ProgressCallback
from .providers import provider_for
from .spotdl import download_via_spotdl
from .ytdlp import download_via_ytdlp

log = logging.getLogger("musicctl")


def into_library(cfg: MusicConfig, src: Path, dry_run: bool = False) -> Path:
    """
    `src`'s place in `Tracks/`, linking or copying it there when it lives elsewhere.

    Raises:
        UsageError: If `Tracks/` already has a different file with that name.
    """
    target = cfg.tracks_dir / src.name
    if src == target or dry_run:
        return target
    if not target.exists():
        link_or_copy(src, target)
    elif not filecmp.cmp(src, target, shallow=False):
        raise UsageError(f"{target} already exists and is a different file; rename {src.name} first.")
    return target


def resolve_and_download(
    cfg: MusicConfig,
    query: str = "",
    artist: str = "",
    title: str = "",
    force_yt: bool = False,
    fallback_yt: bool = True,
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """
    Resolve `query` (or `artist`/`title`) to an audio file in `Tracks/`, downloading if needed.

    Order: an existing local path; a file already in `Tracks/` matching artist and title;
    a registered URL provider; otherwise a text search through spotDL, falling back to
    yt-dlp search (`force_yt` skips spotDL).

    Raises:
        UsageError: If nothing to search for was given.
    """
    if query and Path(query).expanduser().is_file():
        src = Path(query).expanduser().resolve()
        label, dur = probe_audio(src)
        path = into_library(cfg, src, dry_run)
        if on_progress:
            on_progress(100.0, "Reusing local file")
        return TrackResult(path=path, label=label, duration=dur, reused=True)

    provider = provider_for(query) if query else None
    if provider is None and query and not artist and not title and " - " in query:
        artist, title = (part.strip() for part in query.split(" - ", 1))

    existing = find_existing_in_tracks(cfg.tracks_dir, artist, title, merged_files(cfg))
    if existing is not None:
        if on_progress:
            on_progress(100.0, "Already in Tracks/")
        label, dur = probe_audio(existing)
        return TrackResult(path=existing, label=label, duration=dur, reused=True)

    if provider is not None:
        return provider.download(query, cfg, artist, title, dry_run, on_progress)

    search_text = f"{artist} - {title}".strip(" -") if (artist or title) else query
    if not search_text:
        raise UsageError("Provide a URL, 'Artist - Title', or --artist/--title.")

    def ytdlp_search() -> TrackResult:
        return download_via_ytdlp(
            f"ytsearch1:{search_text}",
            cfg,
            artist=artist,
            title=title,
            dry_run=dry_run,
            on_progress=on_progress,
        )

    if force_yt:
        return ytdlp_search()
    try:
        return download_via_spotdl(search_text, cfg, dry_run=dry_run, on_progress=on_progress)
    except Exception as exc:
        if not fallback_yt:
            raise
        log.warning("spotDL failed (%s); falling back to yt-dlp search...", exc)
        return ytdlp_search()
