"""Track lists as text: what track-producing commands print, and `add`/`remove` read from a shell pipe."""

from __future__ import annotations

import json
import logging
import re
import sys
from typing import Any

from ..core.merged import merged_files
from ..core.naming import AUDIO_EXTENSIONS
from ..core.store import PlaylistStore
from ..download.local import find_existing_in_tracks
from ..errors import UsageError
from ..smart.engine import Candidate

log = logging.getLogger("musicctl")

# "  3. Artist - Title [pinned]", "3. Artist - Title  (https://...)", "2026-01-31 10:00  Artist - Title"
_LINE = re.compile(
    r"^\s*(?:\d+\.\s+|\d{4}-\d\d-\d\d \d\d:\d\d\s+)?(?P<label>.*?)"
    r"(?:\s\[pinned\])?(?:\s\s\((?P<url>https?://\S+)\))?\s*$"
)


def track_table(tracks: list[Candidate]) -> tuple[list[dict[str, Any]], str]:
    """`(JSON rows, numbered lines)` for `tracks`."""
    rows = [
        {
            "index": i,
            "label": t.label,
            "artist": t.artist,
            "title": t.title,
            "file": t.filename,
            "url": t.url,
            "duration": t.duration,
        }
        for i, t in enumerate(tracks, start=1)
    ]
    lines = [f"{r['index']:4d}. {r['label']}" + (f"  ({r['url']})" if r["url"] else "") for r in rows]
    return rows, "\n".join(lines)


def _rows(text: str) -> list[dict[str, str]]:
    """`label`/`file`/`url` rows from human output, plain `Artist - Title` lines, or a JSON envelope."""
    if not text.lstrip().startswith(("{", "[")):
        matches = (_LINE.match(line) for line in text.splitlines() if line.strip())
        return [{"label": m["label"], "url": m["url"] or "", "file": ""} for m in matches if m]
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise UsageError(f"stdin is not valid JSON: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("data")
    if isinstance(data, dict):  # `recommend`, `history` and `stats forgotten` wrap their rows
        data = next(
            (v for k in ("recommendations", "plays", "tracks", "forgotten") if (v := data.get(k))), []
        )
    rows = []
    for row in data if isinstance(data, list) else []:
        if isinstance(row, dict):
            label = row.get("label") or f"{row.get('artist') or ''} - {row.get('title') or ''}"
            rows.append(
                {"label": str(label), "url": str(row.get("url") or ""), "file": str(row.get("file") or "")}
            )
    return rows


def parse_tracks(store: PlaylistStore, text: str) -> list[Candidate]:
    """Tracks named in `text`; those not in the library have no `filename`."""
    tracks_dir = store.cfg.tracks_dir
    by_label: dict[str, str] = {}
    for name in store.names():
        for e in store.load(name):
            by_label.setdefault(e.label.casefold(), e.filename)
    if tracks_dir.is_dir():
        audio = (p for p in tracks_dir.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS)
        by_label |= {p.stem.casefold(): p.name for p in audio}
    merged = merged_files(store.cfg)
    found = []
    for row in _rows(text):
        label = row["label"].strip()
        artist, sep, title = (part.strip() for part in label.partition(" - "))
        filename = row["file"] or by_label.get(label.casefold(), "")
        if "/" in filename or not (tracks_dir / filename).is_file():
            filename = ""
        if not filename and not (sep and artist and title):
            log.warning("Not a track, ignored: %s", label)
            continue
        if not filename:
            existing = find_existing_in_tracks(tracks_dir, artist.split(",")[0].strip(), title, merged)
            filename = existing.name if existing else ""
        found.append(Candidate(filename, label, artist if sep else "", title or label, 0, 0, url=row["url"]))
    return found


def read_tracks(store: PlaylistStore) -> list[Candidate]:
    """
    Tracks piped in by another command.

    Raises:
        UsageError: If stdin is a terminal or names no track.
    """
    if sys.stdin.isatty():
        raise UsageError("Name a track, or pipe tracks in: musicctl list Liked | musicctl add -p Mix")
    tracks = parse_tracks(store, sys.stdin.read())
    if not tracks:
        raise UsageError("No tracks on stdin.")
    return tracks
