"""
What a player does, and what every kind of player can be asked.

Players are asked for their status often.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

from ...core.config import MusicConfig
from ...core.liked import liked_files
from ...core.store import PlaylistStore
from ...errors import MusicctlError
from ...smart.tags import Tags, read_tags
from ..mpris import names_of
from ..place import Shuffle, Source
from ..player import (
    Started,
)
from ..player_settings import Repeat

State = Literal["playing", "paused", "stopped"]
ACTIONS = ("pause", "resume", "toggle", "next", "previous", "seek", "volume", "stop")


@dataclass(frozen=True)
class Status:
    """What a player does; unknown values are None.

    Attributes:
        player: Short name (`mpv`, `vlc`...), None when no player runs.
        file: File name, when the track is in `Tracks/`.
        position: Seconds into the track, like `duration`.
        volume: 0 to 100.
        has_next: Whether `next` leads to another song, like `has_previous`.
        muted: None when the player cannot do it, like `shuffle` and `repeat`.
        shuffle_modes: What `shuffle` can be set to now; empty when the player cannot do it.
        queue_version: Another one after every change of what `player queue` returns; None without a queue.
        source: What was chosen to play, when musicctl started it.
        url: Where the song streams from, in a preview.
        preview: The song is not in the library: it counts as no play, and the list before it waits.
        artists: Each artist that the file names; `artist` is all of them in one text.
        liked: The song is in the playlist of liked songs.
        album_artist: That of the whole album by the tags of the file, else its first artist.
    """

    player: str | None = None
    state: State = "stopped"
    artist: str | None = None
    title: str | None = None
    album: str | None = None
    file: str | None = None
    position: float | None = None
    duration: float | None = None
    volume: int | None = None
    can_seek: bool = False
    has_next: bool | None = None
    has_previous: bool | None = None
    muted: bool | None = None
    shuffle: Shuffle | None = None
    shuffle_modes: tuple[Shuffle, ...] = ()
    repeat: Repeat | None = None
    queue_version: int | None = None
    source: Source | None = None
    url: str | None = None
    preview: bool = False
    artists: tuple[str, ...] = ()
    album_artist: str | None = None
    liked: bool = False

    @property
    def track(self) -> tuple[str | None, ...]:
        """Identity of the track."""
        return (self.file, self.artist, self.title, self.album)


class LastTrackError(MusicctlError):
    """`next` on the last track. Nothing went wrong, and the player goes on as `status` says."""

    def __init__(self, status: Status) -> None:
        super().__init__("This is the last song.")
        self.status = status


class Control(Protocol):
    """One running player."""

    @property
    def name(self) -> str:
        """Short name."""
        ...

    @property
    def started(self) -> Started | None:
        """Set when musicctl started it."""
        ...

    @property
    def pid(self) -> int:
        """Tells it apart from the other players."""
        ...

    def status(self) -> Status:
        """Its current state. Raises `MusicctlError` when it does not answer."""
        ...

    def send(self, action: str, value: float) -> None:
        """
        Ask for one of `ACTIONS`; `value` is the position in seconds or the volume (0 to 100).

        Raises:
            MusicctlError: If the player refuses or does not answer.
        """
        ...

    def set_mode(self, mode: str, value: str) -> None:
        """
        Set `shuffle`, `repeat` or `muted` ("on", "off"), named and valued as in `Status`.

        Raises:
            MusicctlError: If the player cannot do it.
        """
        ...


@lru_cache(maxsize=8)
def _tags(path: Path, mtime: float) -> Tags:
    return read_tags(path)


def _known(cfg: MusicConfig, path: str) -> tuple[str | None, Tags]:
    """
    The name and tags of a file in the library (None and nothing for any other).

    A stream has no file, and one may be gone.
    """
    name = Path(path).name
    file = cfg.tracks_dir / name
    try:
        if name and file.samefile(path):
            return name, _tags(file, file.stat().st_mtime)
    except OSError:
        pass
    return None, Tags()


def status_of(
    cfg: MusicConfig,
    player: str | None,
    state: State,
    tags: tuple[str, str, str],
    path: str,
    times: tuple[float | None, float | None],
    volume: float | None,
    can_seek: bool,
) -> Status:
    """`Status` for what a player reports: `tags` are artist, title, album; `times` position, duration."""
    position, duration = times
    artist, title = names_of(tags[0], tags[1], path, cfg.tracks_dir)
    file, known = _known(cfg, path)
    return Status(
        player,
        state,
        artist or None,
        title or Path(path).name or None,
        tags[2] or known.album or None,
        file,
        None if position is None else round(position, 3),
        round(duration, 3) if duration else None,
        None if volume is None else min(100, max(0, round(volume))),
        can_seek,
        artists=known.artists or ((artist,) if artist else ()),
        album_artist=known.album_artist or next(iter(known.artists), None),
        liked=file is not None and file in liked_files(PlaylistStore(cfg)),
    )
