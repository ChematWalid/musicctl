"""CSV and JSON batch file parsers for musicctl."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..formats.base import told_if_odd
from ..formats.csv_format import read_rows
from ..platform.files import read_bytes
from ..platform.reading import read_text


@dataclass(frozen=True)
class BatchItem:
    """Single track request parsed from a CSV or JSON batch file."""

    query: str = ""
    artist: str = ""
    title: str = ""
    playlists: tuple[str, ...] = ()
    position: str = ""


def _split_playlists(raw: Any) -> tuple[str, ...]:
    if not raw:
        return ()
    if isinstance(raw, list):
        return tuple(str(x).strip() for x in raw if str(x).strip())
    parts = [p.strip() for p in str(raw).replace(";", ",").split(",")]
    return tuple(p for p in parts if p)


def _normalize_row_dict(row: dict[str, Any], default_playlist: str = "") -> BatchItem:
    """`default_playlist` is one name, taken as it is: it may contain commas."""
    norm = {str(k).strip().lower(): v for k, v in row.items() if k is not None}

    url = str(norm.get("url") or norm.get("link") or "").strip()
    if not url and norm.get("id") and len(str(norm["id"]).strip()) == 22:
        url = f"https://open.spotify.com/track/{str(norm['id']).strip()}"

    query = str(norm.get("query") or url or "").strip()
    raw_artists = norm.get("artist") or norm.get("artists") or ""
    if isinstance(raw_artists, list):
        artist = ", ".join(str(a).strip() for a in raw_artists if str(a).strip())
    else:
        artist = str(raw_artists).strip()

    title = str(norm.get("title") or norm.get("name") or norm.get("song") or "").strip()
    playlists = _split_playlists(norm.get("playlist") or norm.get("playlists") or [default_playlist])
    position = str(
        norm.get("position")
        if norm.get("position") is not None
        else (norm.get("index") if norm.get("index") is not None else norm.get("at") or "")
    ).strip()

    return BatchItem(
        query=query,
        artist=artist,
        title=title,
        playlists=playlists,
        position=position,
    )


def parse_csv(path: Path) -> list[BatchItem]:
    """Parse a CSV file of tracks."""
    items: list[BatchItem] = []
    for row in read_rows(read_bytes(path).decode("utf-8-sig")):
        item = _normalize_row_dict(row)
        if item.query or item.artist or item.title:
            items.append(item)
    return items


def parse_json(path: Path) -> list[BatchItem]:
    """Parse a JSON batch file (track list, `{tracks: [...]}`, or exported playlist JSON)."""
    data = json.loads(read_text(path))
    items: list[BatchItem] = []

    if isinstance(data, dict):
        pl_name = str(data.get("name") or "")
        tracks = data.get("tracks") or data.get("items") or []
        for t in tracks:
            if isinstance(t, dict):
                items.append(_normalize_row_dict(t, default_playlist=pl_name))
        return items

    if isinstance(data, list):
        for elem in data:
            if not isinstance(elem, dict):
                continue
            if isinstance(elem.get("tracks"), list):
                pl_name = str(elem.get("name") or "")
                for t in elem["tracks"]:
                    if isinstance(t, dict):
                        items.append(_normalize_row_dict(t, default_playlist=pl_name))
            else:
                items.append(_normalize_row_dict(elem))
        return items

    raise ValueError(f"Unsupported JSON structure in {path}")


def load_batch_file(path: Path) -> list[BatchItem]:
    """Load a `.csv` or `.json` batch file."""
    suffix = path.suffix.lower()
    with told_if_odd(path):
        if suffix == ".csv":
            return parse_csv(path)
        if suffix == ".json":
            return parse_json(path)
    raise ValueError(f"Unsupported batch file extension '{suffix}'. Use .csv or .json.")
