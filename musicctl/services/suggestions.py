"""
The songs that were recommended last, and those the user does not want to see again.

`<state_dir>/suggestions.json` keeps the last ones, with their pictures in `suggestions/`, so that they are
there at once and `play --url` knows their names; `dismissed.json` keeps what `recommend dismiss` got.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_bytes, atomic_write_text
from ..core.lock import library_lock
from ..core.naming import normalize_key
from ..download.local import TrackIndex
from ..download.providers import video_url
from ..errors import MusicctlError
from ..platform.files import remove
from ..platform.reading import read_json_if_there, read_text
from ..smart.context import Candidate
from ..smart.tags import Tags
from .covers import image_suffix

log = logging.getLogger("musicctl")

LAST = "suggestions.json"
PICTURES = "suggestions"
DISMISSED = "dismissed.json"
LOCK_FILENAME = "suggestions.lock"
PICTURE_HOSTS = ("ytimg.com", "googleusercontent.com", "ggpht.com")
MAX_PICTURE_BYTES = 2 * 1024**2
PICTURE_SECONDS = 5.0
PICTURE_THREADS = 8


@dataclass(frozen=True)
class Recommendation:
    """
    Single recommended track.

    Attributes:
        seed: What it was found with.
        duration: Seconds.
        thumbnail: Address of a picture.
    """

    artist: str
    title: str
    video_id: str
    url: str
    seed: str
    duration: int | None = None
    album: str | None = None
    thumbnail: str | None = None

    @property
    def label(self) -> str:
        """`Artist - Title`."""
        return f"{self.artist} - {self.title}"

    def wanted(self) -> Candidate:
        """The song to download. The picture of a video is no cover, only that of an album is square."""
        size = re.compile(r"=w\d+-h\d+")
        picture = self.thumbnail if self.thumbnail and size.search(self.thumbnail) else ""
        return Candidate(
            *("", self.label, self.artist, self.title, 0, 0),
            tags=Tags(album=self.album or ""),
            url=self.url,
            picture=size.sub("=w544-h544", picture),
        )


@dataclass(frozen=True)
class Dismissed:
    """Songs that are not recommended any more, by address and by name: a song has several videos."""

    urls: frozenset[str] = frozenset()
    names: frozenset[str] = field(default_factory=frozenset)

    def has(self, song: Recommendation) -> bool:
        """Whether the user does not want `song`."""
        return song.url in self.urls or normalize_key(song.label) in self.names


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        rows = json.loads(read_text(path))
        return [row for row in rows if isinstance(row, dict)]
    except FileNotFoundError:
        return []
    except (ValueError, TypeError) as exc:
        log.warning("Ignoring %s: %s", path, exc)
        return []


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    atomic_write_text(path, json.dumps(rows, ensure_ascii=False))


def last(state_dir: Path) -> list[Recommendation]:
    """The songs that were recommended last, without those dismissed since."""
    unwanted = dismissed(state_dir)
    try:
        songs = [Recommendation(**row) for row in _read(state_dir / LAST)]
    except TypeError as exc:
        log.warning("Ignoring %s: %s", state_dir / LAST, exc)
        return []
    return [song for song in songs if not unwanted.has(song)]


def keep(state_dir: Path, songs: Collection[Recommendation]) -> None:
    """Remember `songs` as the last ones, with their pictures instead of the ones before."""
    with library_lock(state_dir, filename=LOCK_FILENAME):
        _write(state_dir / LAST, [asdict(song) for song in songs])
        folder = state_dir / PICTURES
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        wanted = {song.video_id for song in songs}
        for path in folder.iterdir():
            if path.stem not in wanted:
                remove(path)
        missing = [s for s in songs if s.thumbnail and picture(state_dir, s.video_id) is None]
        with ThreadPoolExecutor(PICTURE_THREADS) as pool:
            for song, data in zip(
                missing, pool.map(_download, [song.thumbnail or "" for song in missing]), strict=True
            ):
                if data:
                    atomic_write_bytes(folder / f"{song.video_id}{image_suffix(data)}", data, 0o600)


def allowed(cfg: MusicConfig) -> bool | None:
    """
    Whether Home may ask YouTube Music for songs by itself, which tells it what is played (None: not asked yet).

    Raises:
        ValueError: If `[recommend] suggestions` means nothing.
    """
    value = cfg.section("recommend").get("suggestions")
    if value is not None and not isinstance(value, bool):
        raise ValueError(f"Config key recommend.suggestions must be true or false, not {value!r}")
    return value


def made(state_dir: Path) -> float | None:
    """When the last ones were found, in seconds since 1970."""
    try:
        return (state_dir / LAST).stat().st_mtime
    except FileNotFoundError:
        return None


def row(cfg: MusicConfig, song: Recommendation, library: TrackIndex) -> dict[str, Any]:
    """`song` with its picture, and its file if the library has it by now."""
    cover = picture(cfg.state_dir, song.video_id)
    return asdict(song) | {
        "file": library.find(song.artist, song.title),
        "cover": str(cover) if cover else None,
    }


def picture(state_dir: Path, video_id: str) -> Path | None:
    """The picture of a song that was recommended last."""
    return next((p for p in (state_dir / PICTURES).glob(f"{video_id}.*") if p.is_file()), None)


def cover(address: str) -> bytes | None:
    """The picture at `address` for the file of a song (None: it does not come, or not from YouTube)."""
    return _download(address)


def _download(thumbnail: str) -> bytes | None:
    """The picture at the address `thumbnail`; without one, the song is shown without."""
    address = urlsplit(thumbnail)
    host = address.hostname or ""
    if address.scheme != "https" or not host.endswith(tuple(f".{name}" for name in PICTURE_HOSTS)):
        log.debug("No picture from %r", thumbnail)
        return None
    try:
        with urllib.request.urlopen(address.geturl(), timeout=PICTURE_SECONDS) as reply:
            data: bytes = reply.read(MAX_PICTURE_BYTES + 1)
    except (OSError, ValueError) as exc:
        log.info("No picture from %s: %s", thumbnail, exc)
        return None
    return data if len(data) <= MAX_PICTURE_BYTES and image_suffix(data) else None


def _unwanted(state_dir: Path) -> list[dict[str, Any]]:
    """The rows of `DISMISSED`, to be written again. Raises `MusicctlError` for a damaged one: it is no empty one."""
    path = state_dir / DISMISSED
    try:
        rows = read_json_if_there(path, [])
    except ValueError as exc:
        raise MusicctlError(f"Cannot read {path}: {exc}. Fix or delete the file.") from exc
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise MusicctlError(f"{path} must contain a list of songs. Fix or delete the file.")
    return rows


def dismissed(state_dir: Path) -> Dismissed:
    """What the user does not want to see again."""
    rows = _read(state_dir / DISMISSED)
    names = frozenset(key for row in rows if (key := normalize_key(str(row.get("label") or ""))))
    return Dismissed(frozenset(str(row.get("url")) for row in rows), names)


def dismiss(state_dir: Path, urls: Iterable[str]) -> list[str]:
    """Leave these songs out from now on; returns their plain addresses. Raises `UsageError` for a bad one."""
    wanted = [video_url(url) for url in urls]
    with library_lock(state_dir, filename=LOCK_FILENAME):
        labels = {
            row.get("url"): f"{row.get('artist')} - {row.get('title')}" for row in _read(state_dir / LAST)
        }
        rows = [row for row in _unwanted(state_dir) if row.get("url") not in wanted]
        _write(state_dir / DISMISSED, rows + [{"url": url, "label": labels.get(url, "")} for url in wanted])
    return wanted


def restore(state_dir: Path, urls: Iterable[str]) -> list[str]:
    """The reverse of `dismiss`."""
    wanted = [video_url(url) for url in urls]
    with library_lock(state_dir, filename=LOCK_FILENAME):
        _write(state_dir / DISMISSED, [r for r in _unwanted(state_dir) if r.get("url") not in wanted])
    return wanted
