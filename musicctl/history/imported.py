"""Plays from files of a service: the "Extended streaming history" that Spotify sends on request."""

from __future__ import annotations

import json
import logging
import zipfile
import zlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from ..core.config import MusicConfig
from ..errors import MusicctlError, UnusableFileError, UsageError
from ..platform.files import read_bytes
from . import journal
from .base import HISTORY, Play
from .cliamp import parse_time
from .everything import SKIP_SECONDS

log = logging.getLogger("musicctl")

NAME = "imported"
MAX_BYTES = 256 * 1024**2
"""Of one JSON file; those of Spotify have about 12 MB."""

END, MILLISECONDS = "ts", "ms_played"
TITLE, ARTIST = "master_metadata_track_name", "master_metadata_album_artist_name"
ALBUM, EPISODE = "master_metadata_album_album_name", "episode_name"
READ = frozenset({END, MILLISECONDS, TITLE, ARTIST, ALBUM, EPISODE})
"""All that is taken from an entry. The others tell the address, country and device of the user."""


class ImportedHistory:
    """What `musicctl history import` has read."""

    name = NAME
    local = True

    def configured(self, cfg: MusicConfig) -> bool:
        """True once something was imported."""
        return (cfg.state_dir / journal.IMPORTED).is_file()

    def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Imported plays after `since`, oldest first."""
        plays = journal.read(cfg.state_dir / journal.IMPORTED)
        return sorted((p for p in plays if since is None or p.played_at > since), key=lambda p: p.played_at)

    def to_scrobble(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
        """Refused: these are plays of years, and most services have them from Spotify already."""
        raise UsageError("Imported plays are not sent to other services.")


@dataclass(frozen=True)
class Imported:
    """What an import found.

    Attributes:
        plays: Songs heard for at least `SKIP_SECONDS`, each once.
        added: Those that were not known before.
        first / last: When the oldest and the latest of `plays` began.
    """

    plays: int
    added: int
    first: datetime | None
    last: datetime | None


def import_files(cfg: MusicConfig, paths: Sequence[Path], dry_run: bool = False) -> Imported:
    """
    Add the plays in `paths` (ZIP or JSON) to the history. Those that are there already are left out.

    The files overlap, so each play is taken once.

    Raises:
        MusicctlError: If a file cannot be read or is something else. Nothing is imported then.
    """
    found = {(p.played_at, p.label): p for path in paths for p in _plays_in(path)}
    plays = sorted(found.values(), key=lambda p: p.played_at)
    target = cfg.state_dir / journal.IMPORTED
    try:
        added = len(journal.missing(journal.read(target), plays)) if dry_run else journal.add(target, plays)
    except OSError as exc:
        raise UnusableFileError(f"The plays cannot be saved: {exc}", cfg.state_dir) from exc
    return Imported(
        len(plays), added, plays[0].played_at if plays else None, plays[-1].played_at if plays else None
    )


def _plays_in(path: Path) -> list[Play]:
    """A file with a password raises `RuntimeError`."""
    try:
        rows = [row for text in _texts(path) for row in _entries(text)]
    except (
        OSError,
        ValueError,
        RecursionError,
        RuntimeError,
        zlib.error,
        zipfile.BadZipFile,
    ) as exc:
        raise MusicctlError(f"Cannot read {path}: {exc}") from exc
    if not rows:
        raise MusicctlError(
            f"{path} has no plays. It has to be the “Extended streaming history” from Spotify, as ZIP or JSON."
        )
    return [play for row in rows if (play := _to_play(row))]


def _texts(path: Path) -> Iterator[bytes]:
    """The JSON files in `path`, or itself."""
    if not zipfile.is_zipfile(path):
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("it is too large")
        yield read_bytes(path)
        return
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = PurePosixPath(info.filename).name
            if not name.lower().endswith(".json") or name.startswith("."):
                continue
            if info.file_size > MAX_BYTES:
                raise ValueError(f"{name} is too large")
            yield archive.read(info)


def _entries(text: bytes) -> list[dict[str, Any]]:
    """The plays in one JSON file, with nothing but `READ`; none if it is about something else."""
    data = json.loads(text, object_hook=lambda row: {key: row[key] for key in READ & row.keys()})
    rows = data if isinstance(data, list) else []
    return [row for row in rows if isinstance(row, dict) and END in row and MILLISECONDS in row]


def _to_play(row: dict[str, Any]) -> Play | None:
    """None for podcasts, videos and what was heard only for a moment."""
    title, artist = row.get(TITLE), row.get(ARTIST)
    if not (title and artist) or row.get(EPISODE):
        return None
    try:
        end, heard = parse_time(str(row[END])), timedelta(milliseconds=int(row[MILLISECONDS]))
        if heard.total_seconds() < SKIP_SECONDS:
            return None
        began = end - heard
    except (ValueError, TypeError, OverflowError) as exc:
        log.warning("Skipping a play without a readable time: %s", exc)
        return None
    if end.tzinfo is None:
        log.warning("Skipping a play without a time zone")
        return None
    seconds, album = round(heard.total_seconds()), str(row.get(ALBUM) or "")
    return Play(began, str(artist), str(title), player="spotify", logged_at=end, heard=seconds, album=album)


HISTORY.register(NAME, ImportedHistory())
