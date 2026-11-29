"""Making every track carry timed lyrics where players look for them."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..core.naming import AUDIO_EXTENSIONS
from ..core.progress import StepProgress, no_progress
from ..errors import MusicctlError
from ..smart.tags import read_tags
from . import lrclib
from .files import read, write

log = logging.getLogger("musicctl")


@dataclass
class LyricsReport:
    """Counts per state and what a fix did."""

    states: Counter[str] = field(default_factory=Counter)
    embedded: int = 0
    fetched: int = 0
    not_found: list[str] = field(default_factory=list)
    failed: int = 0


def audio_files(tracks_dir: Path) -> list[Path]:
    """Every audio file in `tracks_dir`, sorted."""
    return (
        sorted(p for p in tracks_dir.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS)
        if tracks_dir.is_dir()
        else []
    )


def state_of(path: Path) -> str:
    """`ready` (timed LRC in the tag players read), `fixable` (timed elsewhere), `plain` or `missing`."""
    lyrics = read(path)
    if lyrics.kind == "synced":
        return "ready" if lyrics.uslt_synced or path.suffix.lower() != ".mp3" else "fixable"
    return "plain" if lyrics.kind == "plain" else "missing"


def artist_title(path: Path) -> tuple[str, str]:
    """Primary artist and title from tags, else from the `Artist - Title` filename."""
    tags = read_tags(path)
    artist, _sep, title = path.stem.partition(" - ")
    return (tags.artist or artist).split(",")[0].split("/")[0].strip(), tags.title or title or path.stem


def fix(
    files: list[Path], fetch: bool = True, dry_run: bool = False, progress: StepProgress = no_progress
) -> LyricsReport:
    """
    Embed timed LRC where it exists only in SYLT/.lrc, and fetch timed lyrics from LRCLIB
    for tracks with plain or no lyrics. Returns per-state counts and actions.
    """
    report = LyricsReport()
    for idx, path in enumerate(files, start=1):
        progress(idx, len(files), path.name)
        state = state_of(path)
        report.states[state] += 1
        try:
            if state == "fixable":
                if not dry_run:
                    write(path, read(path).lines)
                report.embedded += 1
            elif state in ("plain", "missing") and fetch:
                artist, title = artist_title(path)
                lines = lrclib.fetch(artist, title, read_tags(path).duration)
                if not lines:
                    report.not_found.append(path.stem)
                    continue
                if not dry_run:
                    write(path, lines)
                report.fetched += 1
        except (MusicctlError, OSError) as exc:
            log.warning("Lyrics for %s failed: %s", path.name, exc)
            report.failed += 1
    return report
