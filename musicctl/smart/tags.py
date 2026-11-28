"""Audio tags (genre, year, artist, title, length) via mutagen, cached by file mtime."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import mutagen
from mutagen import MutagenError

from ..core.fsutil import atomic_write_text
from ..core.naming import AUDIO_EXTENSIONS

log = logging.getLogger("musicctl")

CACHE_FILENAME = "tags_cache.json"
_YEAR = re.compile(r"(\d{4})")


@dataclass(frozen=True)
class Tags:
    """Tag values used by smart rules ("" / 0 when absent)."""

    artist: str = ""
    title: str = ""
    genre: str = ""
    year: int = 0
    duration: int = 0
    mtime: float = 0.0


def read_tags(path: Path) -> Tags:
    """Read tags from one file (empty `Tags` if mutagen cannot parse it)."""
    try:
        audio = mutagen.File(path, easy=True)
    except (MutagenError, OSError) as exc:
        log.debug("Cannot read tags of %s: %s", path.name, exc)
        audio = None
    mtime = path.stat().st_mtime
    if audio is None:
        return Tags(mtime=mtime)
    tags = audio.tags or {}

    def first(key: str) -> str:
        values = tags.get(key) or []
        return str(values[0]).strip() if values else ""

    year_match = _YEAR.search(first("date") or first("originaldate"))
    return Tags(
        artist=first("artist").replace("/", ", "),
        title=first("title"),
        genre=first("genre"),
        year=int(year_match.group(1)) if year_match else 0,
        duration=int(getattr(audio.info, "length", 0) or 0),
        mtime=mtime,
    )


class TagCache:
    """`<state_dir>/tags_cache.json`; entries are re-read when a file's mtime changes."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / CACHE_FILENAME
        self.entries: dict[str, Tags] = {}
        self.dirty = False
        if self.path.is_file():
            try:
                self.entries = {
                    k: Tags(**v) for k, v in json.loads(self.path.read_text(encoding="utf-8")).items()
                }
            except (OSError, json.JSONDecodeError, TypeError) as exc:
                log.warning("Rebuilding unreadable %s: %s", self.path, exc)

    def get(self, path: Path) -> Tags:
        """Cached tags for `path`, refreshed when the file changed."""
        cached = self.entries.get(path.name)
        if cached is not None and cached.mtime == path.stat().st_mtime:
            return cached
        tags = read_tags(path)
        self.entries[path.name] = tags
        self.dirty = True
        return tags

    def scan(self, tracks_dir: Path) -> dict[str, Tags]:
        """Tags for every audio file in `tracks_dir` (drops entries for deleted files)."""
        files = (
            [p for p in tracks_dir.iterdir() if p.suffix.lower() in AUDIO_EXTENSIONS]
            if tracks_dir.is_dir()
            else []
        )
        result = {p.name: self.get(p) for p in files}
        if set(self.entries) - set(result):
            self.entries = {k: v for k, v in self.entries.items() if k in result}
            self.dirty = True
        return result

    def save(self) -> None:
        """Persist when something changed."""
        if self.dirty:
            atomic_write_text(
                self.path, json.dumps({k: asdict(v) for k, v in self.entries.items()}, ensure_ascii=False)
            )
            self.dirty = False
