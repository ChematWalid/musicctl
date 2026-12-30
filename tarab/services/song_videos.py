"""
Which video on YouTube Music a song is.

The address in the file comes first: it is the very recording that plays here. Then what a sync or a pull knows,
then a search whose results are checked. When nothing fits there is none: a missing song is better than a wrong one.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..core.progress import StepProgress, no_progress
from ..core.same_song import Recording, difference, of_label
from ..download.spotdl_env import run_json_helper
from ..helpers import HELPERS_DIR
from ..smart.tags import TagCache, Tags
from .song_address import VideoAddresses
from .ytmusic import PushState, synced_video_ids

Origin = Literal["file", "sync", "search", ""]


@dataclass(frozen=True)
class SongVideo:
    """The video of one song.

    Attributes:
        video_id: None when there is none that fits.
        origin: Where it is known from: the address in the file, a sync or pull, or a search ("": nowhere).
        was: Another one that was pushed for this song before, and was wrong.
        problem: Why there is none.
    """

    file: str
    label: str
    video_id: str | None = None
    origin: Origin = ""
    was: str | None = None
    problem: str = ""

    def payload(self) -> dict[str, Any]:
        """For `--json`."""
        return {
            "file": self.file,
            "label": self.label,
            "video_id": self.video_id,
            "from": self.origin or None,
            "was": self.was,
            "problem": self.problem,
        }


def find_videos(
    cfg: MusicConfig,
    entries: Sequence[PlaylistEntry],
    state: PushState,
    progress: StepProgress | None = None,
) -> list[SongVideo]:
    """
    The video of each of `entries`; `state` is only read.

    Raises:
        MusicctlError: If the search does not work: then nothing is known, which is not the same as no match.
    """
    songs = {entry.filename: entry for entry in entries}
    addresses, synced = VideoAddresses(cfg.state_dir), synced_video_ids(cfg)
    found: dict[str, SongVideo] = {}
    try:
        for file, entry in songs.items():
            known: list[tuple[Origin, str]] = [
                ("file", addresses.get(cfg.tracks_dir / file)),
                ("sync", synced.get(file, "")),
                ("sync", state.known(file, "sync")),
                ("search", state.known(file, "search")),
            ]
            for origin, video_id in known:
                if video_id and not state.gone.recently_missed(video_id):
                    found[file] = _video(entry, state, video_id, origin)
                    break
    finally:
        addresses.save()
    unknown = [entry for file, entry in songs.items() if file not in found]
    recordings = _recordings(cfg, unknown)
    for entry, song, results in zip(unknown, recordings, _search(recordings, progress), strict=True):
        found[entry.filename] = _checked(entry, song, results, state)
    return [found[entry.filename] for entry in entries]


def _video(
    entry: PlaylistEntry, state: PushState, video_id: str | None, origin: Origin, problem: str = ""
) -> SongVideo:
    before = state.videos.get(entry.filename)
    was = before if before != video_id else None
    return SongVideo(entry.filename, entry.label, video_id, origin, was, problem)


def _recordings(cfg: MusicConfig, entries: Sequence[PlaylistEntry]) -> list[Recording]:
    """What the tags of the songs say, else the playlist."""
    if not entries:
        return []
    cache, songs = TagCache(cfg.state_dir), []
    try:
        for entry in entries:
            path, listed = cfg.tracks_dir / entry.filename, of_label(entry.label, entry.duration)
            tags = cache.get(path) if path.is_file() else Tags()
            artists, seconds = tags.artists or listed.artists, tags.duration or entry.duration
            songs.append(Recording(tags.title or listed.title, artists, seconds, tags.album))
    finally:
        cache.save()
    return songs


def _search(songs: Sequence[Recording], progress: StepProgress | None) -> list[list[dict[str, Any]]]:
    """
    The results of YouTube Music for each of `songs`, without a login.

    The searches are in a file, since a command-line argument is limited to 128 KB.
    """
    if not songs:
        return []
    texts = [f"{', '.join(song.artists)} {song.title}".strip() for song in songs]
    with tempfile.TemporaryDirectory(prefix="musicctl-search-") as tmp:
        file = Path(tmp) / "searches.json"
        file.write_text(json.dumps(texts), encoding="utf-8")
        answer: list[list[dict[str, Any]]] = run_json_helper(
            HELPERS_DIR / "ytm_search.py",
            str(file),
            what="Searching YouTube Music",
            progress=progress or no_progress,
        )
    return answer


def _checked(
    entry: PlaylistEntry, wanted: Recording, results: list[dict[str, Any]], state: PushState
) -> SongVideo:
    """The first of `results` that is the song `wanted`; one that was pushed before is preferred."""
    if not (wanted.artists and wanted.seconds):
        return _video(
            entry, state, None, "", "its artist or length is not known, so no result can be checked"
        )
    before = state.videos.get(entry.filename)
    fitting, reasons = [], []
    for result in results:
        song = Recording(
            result["title"], tuple(result["artists"]), result["seconds"] or 0, result["album"] or ""
        )
        if not (song.artists and song.seconds) or state.gone.recently_missed(result["id"]):
            continue
        if reason := difference(wanted, song):
            reasons.append(f"“{', '.join(song.artists)} - {song.title}” is not it: {reason}")
        else:
            fitting.append(result["id"])
    if fitting:
        return _video(entry, state, before if before in fitting else fitting[0], "search")
    return _video(entry, state, None, "", reasons[0] if reasons else "YouTube Music finds nothing for it")
