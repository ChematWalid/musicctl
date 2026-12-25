"""Track resolution chain: local file -> existing in Tracks/ -> URL provider -> text search."""

from __future__ import annotations

import filecmp
import logging
from collections.abc import Collection
from pathlib import Path

from ..core.config import MusicConfig
from ..core.downloading import keep_song, take_turn
from ..core.fsutil import leads_to, link_or_copy, on_another_computer
from ..core.merged import merged_files
from ..core.models import TrackResult
from ..core.naming import AUDIO_EXTENSIONS
from ..core.same_song import Recording
from ..errors import FullDiskError, UsageError
from .local import find_existing_in_tracks
from .patience import YouTubeRefusesError
from .plain_words import plain_words
from .probe import probe_audio
from .progress import ProgressCallback
from .providers import provider_for
from .same_song import Choice, NoSameSongError, check_file, download_same_song
from .spotdl import download_via_spotdl

log = logging.getLogger("musicctl")

SPOTDL, YOUTUBE = "spotdl", "youtube"
"""Where a song can be searched, in this order."""


def into_library(cfg: MusicConfig, src: Path, dry_run: bool = False) -> Path:
    """
    `src`'s place in `Tracks/`, linking or copying it there when it lives elsewhere.

    Raises:
        UsageError: If it is no audio file, or `Tracks/` already has a different file with that name.
    """
    if src.suffix.lower() not in AUDIO_EXTENSIONS or leads_to(src, AUDIO_EXTENSIONS) is None:
        raise UsageError(f"{src} is not an audio file ({', '.join(sorted(AUDIO_EXTENSIONS))}).")
    target = cfg.tracks_dir / src.name
    if src == target or dry_run:
        return target
    keep_song(target.name)
    if not target.exists():
        link_or_copy(src, target)
    elif not filecmp.cmp(src, target, shallow=False):
        raise UsageError(f"{target} already exists and is a different file; rename {src.name} first.")
    return target


def _reused(found: Path, path: Path, why: str, on_progress: ProgressCallback | None) -> TrackResult:
    """The file `found`, which is `path` in the library."""
    label, duration = probe_audio(found)
    if on_progress:
        on_progress(100.0, why)
    return TrackResult(path=path, label=label, duration=duration, reused=True)


def _spotdl_song(
    cfg: MusicConfig,
    song: str,
    wanted: Recording,
    names: tuple[str, str],
    on_progress: ProgressCallback | None,
) -> TrackResult:
    """What spotDL finds for `song`. Raises `NoSameSongError` when that is another one, whose file is not kept."""

    def check(path: Path) -> None:
        if other := check_file(path, wanted):
            raise NoSameSongError(song, names, [other])

    return download_via_spotdl(plain_words(song), cfg, on_progress=on_progress, check=check)


def _search(
    cfg: MusicConfig,
    song: str,
    wanted: Recording,
    names: tuple[str, str],
    searches: Collection[str],
    on_progress: ProgressCallback | None,
) -> TrackResult:
    """The song from the first of `searches` that finds it."""
    refused: list[Choice] = []
    if SPOTDL in searches:
        try:
            return _spotdl_song(cfg, song, wanted, names, on_progress)
        except (YouTubeRefusesError, FullDiskError):
            raise
        except Exception as exc:
            if YOUTUBE not in searches:
                raise
            log.info("spotDL did not find it (%s): searching YouTube.", exc)
            refused = exc.choices if isinstance(exc, NoSameSongError) else []
    return download_same_song(cfg, song, wanted, names, refused, on_progress)


def written_by_others(query: str) -> str:
    """`query` from a file that may be from somebody else. Raises `UsageError` for a path on another computer."""
    if on_another_computer(Path(query)):
        raise UsageError(
            f"{query} is on another computer, so it was not opened. If you know that one, add its songs yourself.",
            action="add_songs",
        )
    return query


def resolve_and_download(
    cfg: MusicConfig,
    query: str = "",
    artist: str = "",
    title: str = "",
    searches: Collection[str] = (SPOTDL, YOUTUBE),
    dry_run: bool = False,
    on_progress: ProgressCallback | None = None,
    seconds: float = 0.0,
) -> TrackResult:
    """
    Resolve `query` (or `artist`/`title`) to an audio file in `Tracks/`, downloading if needed.

    Order: an existing local path; a file already in `Tracks/` matching artist and title;
    a registered URL provider; otherwise a text search through spotDL, then on YouTube
    (only those in `searches`). Words that do not say which of them are the artist are looked
    for on YouTube alone: that takes seconds, and spotDL a minute or more. What a search finds has to be the song that was asked for,
    also in its length if `seconds` says it; a link is taken as it is.

    A dry run does not search: that takes time, and only the download shows whether it worked. Playlists write
    -1 when they do not know the length.

    Raises:
        UsageError: If nothing to search for was given, or a file that is no song.
        NoSameSongError: If the search found only other songs.
        YouTubeRefusesError: If YouTube refuses this computer.
        LibraryBusyError: If others download for too long.
    """
    if query and Path(query).expanduser().is_file():
        src = Path(query).expanduser().resolve()
        return _reused(src, into_library(cfg, src, dry_run), "Reusing local file", on_progress)

    provider = provider_for(query) if query else None
    if provider is None and query and not artist and not title and " - " in query:
        artist, title = (part.strip() for part in query.split(" - ", 1))

    existing = find_existing_in_tracks(cfg.tracks_dir, artist, title, merged_files(cfg))
    if existing is not None:
        return _reused(existing, existing, "Already in Tracks/", on_progress)

    if not dry_run:
        take_turn()
    if provider is not None:
        return provider.download(query, cfg, artist, title, dry_run, on_progress)

    search_text = f"{artist} - {title}".strip(" -") if (artist or title) else query
    if not search_text:
        raise UsageError("Provide a URL, 'Artist - Title', or --artist/--title.")

    if dry_run:
        return TrackResult(cfg.tracks_dir / f"{search_text}.{cfg.audio_format}", search_text, 0)
    if not (artist or title) and YOUTUBE in searches:
        searches = (YOUTUBE,)
    seconds = max(seconds, 0)
    wanted = Recording(title, (artist,), seconds) if artist and title else Recording(search_text, (), seconds)
    return _search(cfg, search_text, wanted, (artist, title), searches, on_progress)
