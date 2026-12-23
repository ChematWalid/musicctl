"""Pushing a playlist to YouTube Music (seen by Metrolist etc.), and checking what has become of it there."""

from __future__ import annotations

import json
import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.models import PlaylistEntry
from ..core.progress import StepProgress, no_progress
from ..core.same_song import Recording, difference, of_label
from ..download.spotdl_env import run_json_helper
from ..helpers import HELPERS_DIR
from ..remotes import load_base, push_finished, push_started
from .song_videos import SongVideo, find_videos
from .ytmusic import PushState, remote_playlist, require_auth

log = logging.getLogger("musicctl")

REFUSED = "YouTube does not take the video any more"


@dataclass(frozen=True)
class Pushed:
    """What came of a push.

    Attributes:
        songs: One for each entry of the playlist, in its order.
        in_order: Whether they have the same order there (None: it could not be read back).
    """

    songs: list[SongVideo]
    in_order: bool | None = None

    @property
    def missing(self) -> list[SongVideo]:
        """The songs that were not pushed."""
        return [song for song in self.songs if song.video_id is None]

    @property
    def corrected(self) -> list[SongVideo]:
        """The songs that had a wrong video before."""
        return [song for song in self.songs if song.was]

    def payload(self) -> dict[str, Any]:
        """For `--json`."""
        return {
            "tracks": len(self.songs),
            "pushed": len(self.songs) - len(self.missing),
            "not_found": len(self.missing),
            "corrected": len(self.corrected),
            "in_order": self.in_order,
            "songs": [song.payload() for song in self.songs],
        }


def push_playlist(
    cfg: MusicConfig,
    name: str,
    entries: list[PlaylistEntry],
    privacy: str = "PRIVATE",
    progress: StepProgress | None = None,
) -> Pushed:
    """
    Create or replace the YouTube Music playlist `name` with the songs of `entries`.

    A video that YouTube does not take is replaced once by another one of the same song. When none of the songs
    can be pushed, the playlist there stays as it is.

    Raises:
        MusicctlError: Without a login, or when YouTube Music does not answer.
    """
    auth = require_auth(cfg)
    state = PushState(cfg.state_dir)
    songs = find_videos(cfg, entries, state, progress)
    _remember(state, songs)

    def send() -> dict[str, Any]:
        ids = [song.video_id for song in songs if song.video_id]
        return _send(cfg, state, auth, name, privacy, ids, progress)

    if entries and not any(song.video_id for song in songs):
        return Pushed(songs)
    push_started(cfg.state_dir, "ytmusic", name)
    result = send()
    there = _positions(songs, result)
    if dead := [i for i, song in enumerate(songs) if song.video_id and there[i] is None]:
        songs, again = _without(cfg, state, entries, songs, dead, progress)
        if again:
            result = send()
        there = _positions(songs, result)
        songs = [
            replace(song, video_id=None, origin="", problem=REFUSED) if song.video_id and at is None else song
            for song, at in zip(songs, there, strict=True)
        ]
    return _finish(cfg, name, songs, there, result.get("remote"))


def _remember(state: PushState, songs: list[SongVideo]) -> None:
    """Before the push: which video a song is does not depend on whether that works."""
    for song in songs:
        state.note(song.file, song.video_id, song.origin)
    state.save()


def _without(
    cfg: MusicConfig,
    state: PushState,
    entries: list[PlaylistEntry],
    songs: list[SongVideo],
    dead: list[int],
    progress: StepProgress | None,
) -> tuple[list[SongVideo], bool]:
    """`songs` with other videos for the `dead` ones, and whether there is any."""
    for i in dead:
        state.gone[songs[i].file] = str(songs[i].video_id)
    found = find_videos(cfg, [entries[i] for i in dead], state, progress)
    better = list(songs)
    for i, song in zip(dead, found, strict=True):
        better[i] = song if song.video_id else replace(song, problem=f"{REFUSED}, and {song.problem}")
    _remember(state, [better[i] for i in dead])
    return better, any(song.video_id for song in found)


def _send(
    cfg: MusicConfig,
    state: PushState,
    auth: Path,
    name: str,
    privacy: str,
    video_ids: list[str],
    progress: StepProgress | None,
) -> dict[str, Any]:
    """Make the playlist there have `video_ids`; returns what `ytm_push.py` prints."""
    payload = {
        "name": name,
        # A playlist that was only pulled so far is updated too, not duplicated.
        "playlist_id": state.playlists.get(name) or load_base(cfg.state_dir, "ytmusic", name).id or None,
        "privacy": privacy,
        "video_ids": video_ids,
    }
    with tempfile.TemporaryDirectory(prefix="musicctl-push-") as tmp:
        payload_file = Path(tmp) / "payload.json"  # a command-line argument is limited to 128 KB
        payload_file.write_text(json.dumps(payload), encoding="utf-8")
        result: dict[str, Any] = run_json_helper(
            HELPERS_DIR / "ytm_push.py",
            str(auth),
            str(payload_file),
            what=f"Pushing '{name}' to YouTube Music",
            progress=progress or no_progress,
        )
    state.playlists[name] = str(result["playlist_id"])
    state.save()
    return result


def _positions(songs: list[SongVideo], result: dict[str, Any]) -> list[int | None]:
    """
    Where each song is in the playlist that was read back (None: nowhere).

    YouTube may show another id for a song, that of its audio or its video version: then the song at its place
    is it, or one with the same name. Without the playlist, what was not refused counts as there.
    """
    refused = set(result["refused"])
    sent = [i for i, song in enumerate(songs) if song.video_id and song.video_id not in refused]
    places: list[int | None] = [None] * len(songs)
    if not result.get("remote"):
        for i in sent:
            places[i] = i
        return places
    tracks = result["remote"]["tracks"]
    free = {at for at, track in enumerate(tracks) if track["id"] and track.get("available", True)}

    def claim(fits: Callable[[int, int], bool]) -> None:
        for turn, i in enumerate(sent):
            if (
                places[i] is None
                and (at := next((a for a in sorted(free) if fits(a, turn)), None)) is not None
            ):
                places[i] = at
                free.discard(at)

    claim(lambda at, turn: tracks[at]["id"] == songs[sent[turn]].video_id)
    if len(tracks) == len(sent):
        claim(lambda at, turn: at == turn)
    claim(lambda at, turn: _same_name(tracks[at], songs[sent[turn]]))
    return places


def _same_name(track: dict[str, Any], song: SongVideo) -> bool:
    return not difference(of_label(song.label), Recording(track["title"], tuple(track["artists"])))


def _finish(
    cfg: MusicConfig,
    name: str,
    songs: list[SongVideo],
    places: list[int | None],
    remote: dict[str, Any] | None,
) -> Pushed:
    """Record what is there now, under the ids that YouTube shows: `pull` compares with them."""
    if not remote:
        return Pushed(songs)
    ids = {
        song.file: remote["tracks"][at]["id"]
        for song, at in zip(songs, places, strict=True)
        if song.video_id and at is not None
    }
    push_finished(cfg.state_dir, "ytmusic", name, ids, lambda: remote_playlist(remote))
    order = [at for at in places if at is not None]
    if order != sorted(order):
        log.warning("The songs of '%s' have another order on YouTube Music.", name)
    return Pushed(songs, order == sorted(order))
