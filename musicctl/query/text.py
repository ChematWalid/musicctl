"""Track lists as text: what track-producing commands print, and `add`/`remove` read from a shell pipe."""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Collection
from pathlib import Path
from typing import Any

from ..core.merged import merged_files
from ..core.naming import AUDIO_EXTENSIONS
from ..core.store import PlaylistStore
from ..download.local import find_existing_in_tracks
from ..errors import UsageError
from ..services.collections import album_artist_of, artists_of
from ..smart.context import Candidate
from ..smart.sorting import added, sort_texts
from ..smart.tags import TagCache

log = logging.getLogger("musicctl")

_LINE = re.compile(
    r"^\s*(?:\d+\.\s+|\d{4}-\d\d-\d\d \d\d:\d\d\s+)?(?P<label>.*?)"
    r"(?:\s\[pinned\])?(?:\s\s\((?P<url>https?://\S+)\))?\s*$"
)
"""Such as "  3. Artist - Title [pinned]", "3. Artist - Title  (https://...)", "2026-01-31 10:00  Artist - Title"."""

_JSON = re.compile(r'\s*(?:\{\s*"|\[\s*[{\]])')
"""And not an artist such as [ALEXANDROS]."""


def track_table(
    tracks: list[Candidate],
    liked: Collection[str],
    positions: list[int] | None = None,
    with_plays: bool = False,
) -> tuple[list[dict[str, Any]], str]:
    """
    `(JSON rows, numbered lines)` for `tracks`, numbered by `positions` (default: 1, 2, 3...).

    `liked` has the files that are liked. `with_plays` tells that the plays of `tracks` were read; else they are `null`.
    """
    rows = [
        {
            "index": i,
            "label": t.label,
            "artist": t.artist,
            "artists": list(artists_of(t)),
            "album_artist": album_artist_of(t) if t.tags.album else "",
            "title": t.title,
            "file": t.filename,
            "url": t.url,
            "duration": t.duration,
            "album": t.tags.album,
            "genre": t.tags.genre,
            "year": t.tags.year or None,
            "liked": t.filename in liked,
            "added": added(t) or None,
            "plays": t.plays if with_plays else None,
            "last_played": t.last_played.timestamp() if with_plays and t.last_played else None,
            "sort": sort_texts(t),
        }
        for i, t in zip(positions or range(1, len(tracks) + 1), tracks, strict=True)
    ]
    lines = [f"{r['index']:4d}. {r['label']}" + (f"  ({r['url']})" if r["url"] else "") for r in rows]
    return rows, "\n".join(lines)


def _rows(text: str) -> list[dict[str, Any]]:
    """
    `label`/`file`/`url`/`duration` rows from human output, plain `Artist - Title` lines, or JSON.

    `recommend`, `history` and `stats forgotten` wrap their rows.
    """
    if not _JSON.match(text):
        matches = (_LINE.match(line) for line in text.splitlines() if line.strip())
        return [{"label": m["label"], "url": m["url"] or ""} for m in matches if m]
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise UsageError(f"stdin is not valid JSON: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("data")
    if isinstance(data, dict):
        data = next(
            (v for k in ("recommendations", "plays", "tracks", "forgotten") if (v := data.get(k))), []
        )
    rows = []
    for row in data if isinstance(data, list) else []:
        if isinstance(row, dict):
            label = row.get("label") or f"{row.get('artist') or ''} - {row.get('title') or ''}"
            texts = {key: str(row.get(key) or "") for key in ("url", "file")}
            length = row.get("duration")
            duration = int(length) if isinstance(length, int | float) else 0
            rows.append({"label": str(label), **texts, "duration": duration})
    return rows


def parse_tracks(store: PlaylistStore, text: str) -> list[Candidate]:
    """Tracks named in `text`; those not in the library have no `filename`."""
    return find_tracks(store, _rows(text))


def _known_labels(store: PlaylistStore) -> tuple[dict[str, str], dict[str, int]]:
    """Files by label in lower case, and the lengths by file, from the playlists and the names of the files."""
    by_label: dict[str, str] = {}
    durations: dict[str, int] = {}
    for name in store.names():
        for e in store.load(name):
            by_label.setdefault(e.label.casefold(), e.filename)
            durations[e.filename] = durations.get(e.filename) or e.duration
    tracks_dir = store.cfg.tracks_dir
    if tracks_dir.is_dir():
        audio = (p for p in tracks_dir.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS)
        by_label |= {p.stem.casefold(): p.name for p in audio}
    return by_label, durations


def find_tracks(store: PlaylistStore, rows: list[dict[str, Any]]) -> list[Candidate]:
    """Tracks for `rows` (a `label`, and maybe `file`, `url` and `duration`)."""
    tracks_dir = store.cfg.tracks_dir
    by_label, durations = _known_labels(store)
    merged = merged_files(store.cfg)
    cache = TagCache(store.cfg.state_dir)
    found = []
    for row in rows:
        label = row["label"].strip()
        artist, sep, title = (part.strip() for part in label.partition(" - "))
        filename = row.get("file") or by_label.get(label.casefold(), "")
        if Path(filename).name != filename or not (tracks_dir / filename).is_file():
            filename = ""
        if not filename and not (sep and artist and title):
            log.warning("Not a song, ignored: %s", label)
            continue
        if not filename:
            existing = find_existing_in_tracks(tracks_dir, artist.split(",")[0].strip(), title, merged)
            filename = existing.name if existing else ""
        duration = row.get("duration") or durations.get(filename)
        if filename and not duration:
            duration = cache.get(tracks_dir / filename).duration
        found.append(
            Candidate(
                filename,
                label,
                artist if sep else "",
                title or label,
                duration or 0,
                0,
                url=row.get("url", ""),
            )
        )
    cache.save()
    return found


def read_tracks(store: PlaylistStore) -> list[Candidate]:
    """
    Tracks piped in by another command.

    Raises:
        UsageError: If stdin is a terminal or names no track.
    """
    if sys.stdin.isatty():
        raise UsageError("Name a song, or pipe songs in from another command.")
    tracks = parse_tracks(store, sys.stdin.read())
    if not tracks:
        raise UsageError("No songs on stdin.")
    return tracks
