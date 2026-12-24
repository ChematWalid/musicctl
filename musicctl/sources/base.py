"""Source interface: a remote service whose playlists are mirrored into the library."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from ..core.config import MusicConfig
from ..core.progress import StepProgress, no_progress
from ..registry import Registry


@dataclass
class Trouble:
    """
    Why a song was not downloaded, and the address of the closest that was found ("": not known).

    `later`: there is nothing wrong with it, YouTube refused this computer.
    """

    why: str = ""
    url: str = ""
    later: bool = False


@dataclass(frozen=True)
class RemoteTrack:
    """One track occurrence in a remote playlist.

    Attributes:
        source_id: Stable id within the source (e.g. Spotify track id), "" if unknown; key of the tracks index.
        url: URL the source's downloader accepts.
        title: Track title.
        artists: Credited artists, primary first.
        duration: Seconds (0 when unknown).
        playlist: Remote playlist name.
        playlist_url: Remote playlist URL (disambiguates playlists with equal names).
        position: 1-based position in the remote playlist, if known.
        trouble: Filled in by the source when it cannot download the song.
    """

    source_id: str
    url: str
    title: str
    artists: tuple[str, ...]
    duration: int
    playlist: str
    playlist_url: str
    position: int | None
    trouble: Trouble = field(default_factory=Trouble, compare=False)

    @property
    def expected_stem(self) -> str:
        """`Artists - Title` as downloaders name the file."""
        return f"{', '.join(self.artists or ('Unknown',))} - {self.title or 'Unknown'}"

    @property
    def primary_artist(self) -> str:
        """First credited artist ("" if none)."""
        return self.artists[0] if self.artists else ""

    @classmethod
    def from_spotdl(cls, song: dict[str, Any]) -> RemoteTrack:
        """Build from a spotDL `.spotdl` / spotapi song dict."""
        artists = song.get("artists") or ([song["artist"]] if song.get("artist") else [])
        position = song.get("list_position")
        return cls(
            source_id=str(song.get("song_id") or ""),
            url=str(song.get("url") or ""),
            title=str(song.get("name") or ""),
            artists=tuple(str(a) for a in artists),
            duration=int(song.get("duration") or 0),
            playlist=str(song.get("list_name") or "").strip(),
            playlist_url=str(song.get("list_url") or ""),
            position=int(position) if position is not None else None,
        )


@dataclass(frozen=True)
class FetchRequest:
    """What to fetch from a source.

    Attributes:
        queries: Source-specific queries (URLs, profile links, special words); empty = configured ones.
        include_liked: Also fetch the user's liked/saved tracks where supported.
        failed: Filled in by the source: queries it could not fetch. Nothing is removed
            from the library when this is not empty.
        empty: Filled in by the source: names of playlists that exist but returned no tracks
            (their local copies are kept).
    """

    queries: tuple[str, ...] = ()
    include_liked: bool = False
    failed: list[str] = field(default_factory=list)
    empty: list[str] = field(default_factory=list)

    def tracks(self, songs: list[dict[str, Any]]) -> list[RemoteTrack]:
        """Parse helper output; songs with only a `list_name` mark empty playlists and go to `empty`."""
        self.empty.extend(str(s["list_name"]) for s in songs if s.keys() == {"list_name"})
        return [RemoteTrack.from_spotdl(s) for s in songs if s.keys() != {"list_name"}]


@runtime_checkable
class Source(Protocol):
    """Lists remote playlists and downloads their tracks into `Tracks/`.

    Attributes:
        name: Registry name, also the CLI argument of `musicctl sync <name>`.
    """

    name: str

    def configured(self, cfg: MusicConfig) -> bool:
        """Whether the user configured this source (it then runs on a bare `musicctl sync`)."""
        ...

    def fetch(self, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
        """Every track occurrence of every requested playlist, in playlist order (failures go to `request.failed`)."""
        ...

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: StepProgress = no_progress
    ) -> list[Path]:
        """Download `tracks` into `Tracks/` (reporting progress); returns paths the downloader reported."""
        ...


SOURCES: Registry[Source] = Registry("source", "musicctl.sources")
