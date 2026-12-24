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
from ..errors import MusicctlError
from ..helpers import HELPERS_DIR
from ..remotes import load_base, push_finished, push_started, save_base
from .song_videos import SongVideo, find_videos
from .ytmusic import PRIVACY_CHOICES, PushState, login_in_use, remote_playlist, require_auth

log = logging.getLogger("musicctl")

MOST = 5000
"""Songs in one playlist on YouTube Music."""
REFUSED = "YouTube does not take the video any more"


@dataclass(frozen=True)
class Pushed:
    """What came of a push.

    Attributes:
        songs: One for each entry of the playlist, in its order.
        confirmed: Whether YouTube shows what was pushed (False: not yet; None: nothing was pushed).
        in_order: Whether they have the same order there (None: not confirmed).
    """

    songs: list[SongVideo]
    confirmed: bool | None = None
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
            "confirmed": self.confirmed,
            "in_order": self.in_order,
            "songs": [song.payload() for song in self.songs],
        }


def push_playlist(
    cfg: MusicConfig,
    name: str,
    entries: list[PlaylistEntry],
    privacy: str = PRIVACY_CHOICES[0],
    progress: StepProgress | None = None,
) -> Pushed:
    """
    Create or replace the YouTube Music playlist `name` with the songs of `entries`.

    A video that YouTube does not take is replaced once by another one of the same song. When none of the songs
    can be pushed, the playlist there stays as it is. YouTube may show the new songs later: then nothing is
    concluded from those that are not there.

    Raises:
        MusicctlError: Without a login, when YouTube Music does not answer, or when there are too many songs.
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
    return _finish(cfg, name, songs, there, result["remote"])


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
    """
    `songs` with other videos for the `dead` ones, and whether there is any.

    A song whose video is gone was not wrong before.
    """
    for i in dead:
        state.gone.miss(str(songs[i].video_id))
    state.gone.save()
    found = find_videos(cfg, [entries[i] for i in dead], state, progress)
    better = list(songs)
    for i, song in zip(dead, found, strict=True):
        problem = f"{REFUSED}, and {song.problem}" if song.problem else ""
        better[i] = replace(song, was=songs[i].was, problem=problem)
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
    """
    Make the playlist there have `video_ids`; returns what `ytm_push.py` prints.

    A playlist that was only pulled so far is updated too, not made twice. The songs are in a file, since a
    command-line argument is limited to 128 KB.
    """
    base = load_base(cfg.state_dir, "ytmusic", name)
    payload = {
        "name": name,
        "playlist_id": state.playlists.get(name) or base.id or None,
        "privacy": privacy,
        "video_ids": video_ids,
    }
    push_started(cfg.state_dir, "ytmusic", name)
    with login_in_use(cfg), tempfile.TemporaryDirectory(prefix="musicctl-push-") as tmp:
        payload_file = Path(tmp) / "payload.json"
        payload_file.write_text(json.dumps(payload), encoding="utf-8")
        result: dict[str, Any] = run_json_helper(
            HELPERS_DIR / "ytm_push.py",
            str(auth),
            str(payload_file),
            what=f"Pushing '{name}' to YouTube Music",
            progress=progress or no_progress,
        )
    if "too_many" in result:
        if base.id:
            save_base(cfg.state_dir, "ytmusic", name, base)
        raise MusicctlError(_too_many(name, result["too_many"], len(video_ids)))
    state.playlists[name] = str(result["playlist_id"])
    state.save()
    return result


def _too_many(name: str, there: int, new: int) -> str:
    if new > MOST:
        return (
            f"'{name}' has {new} songs, and a playlist on YouTube Music at most {MOST}: nothing was changed."
        )
    return (
        f"'{name}' has {there} songs on YouTube Music and {new} here. The old ones go only after the new ones are "
        f"there, and together they are more than the {MOST} that a playlist can have: nothing was changed. "
        f"Delete the playlist there, and the next push makes it anew."
    )


def _positions(songs: list[SongVideo], result: dict[str, Any]) -> list[int | None]:
    """
    Where each song is in the playlist that was read back (None: YouTube does not take it).

    YouTube may show another id for a song, that of its audio or its video version: then the song at its place
    is it, or one with the same name. What is missing counts as gone only if YouTube counts it without showing
    it. Else, and without the playlist (`remote` is made None then), all that was not refused counts as there.
    """
    refused = set(result["refused"])
    sent = [i for i, song in enumerate(songs) if song.video_id and song.video_id not in refused]
    if remote := result["remote"]:
        places = _claimed(songs, sent, remote["tracks"])
        not_shown = (remote["hidden"] if remote["counted"] else 0) + sum(
            1 for track in remote["tracks"] if not _is_shown(track)
        )
        if sum(1 for i in sent if places[i] is None) <= not_shown - result["stayed"]:
            return places
        result["remote"] = None
    return [i if i in set(sent) else None for i in range(len(songs))]


def _is_shown(track: dict[str, Any]) -> bool:
    return bool(track["id"] and track["available"])


def _claimed(songs: list[SongVideo], sent: list[int], tracks: list[dict[str, Any]]) -> list[int | None]:
    """The track of each song of `sent`; the surest signs first."""
    places: list[int | None] = [None] * len(songs)
    free = {at for at, track in enumerate(tracks) if _is_shown(track)}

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
    """
    Record what is there now, under the ids that YouTube shows: `pull` compares with them.

    A base from half of the playlist would make `pull` see removals.
    """
    if not remote:
        log.warning(
            "YouTube Music does not show all songs of '%s' yet, so they could not be checked. "
            "The next push or pull looks again.",
            name,
        )
        return Pushed(songs, False)
    ids = {
        song.file: remote["tracks"][at]["id"]
        for song, at in zip(songs, places, strict=True)
        if song.video_id and at is not None
    }
    push_finished(cfg.state_dir, "ytmusic", name, ids, lambda: remote_playlist(remote))
    order = [at for at in places if at is not None]
    if order != sorted(order):
        log.warning("The songs of '%s' have another order on YouTube Music.", name)
    return Pushed(songs, True, order == sorted(order))
