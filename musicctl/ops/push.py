"""What a push to YouTube Music would change there."""

from __future__ import annotations

from pathlib import Path

from ..core.store import PlaylistStore
from ..remotes import load_base
from ..services.song_videos import SongVideo
from ..services.ytmusic import PushState, require_auth
from ..ui.planned import Planned, planned
from ..ui.plural import count
from .pull import compare

SERVICE = "ytmusic"
WATCH = "https://music.youtube.com/watch?v="


def push_changes(store: PlaylistStore, name: str, privacy: str, videos: list[SongVideo]) -> list[Planned]:
    """
    What pushing the playlist `name` as `videos` would change; reads its copy on the service.

    Raises:
        MusicctlError: Without a login, or if the copy cannot be read.
    """
    state_dir = store.cfg.state_dir
    require_auth(store.cfg)
    if not (PushState(state_dir).playlists.get(name) or load_base(state_dir, SERVICE, name).id):
        songs = [video.label for video in videos if video.video_id]
        return [
            Planned(f"create the {privacy.lower()} playlist {name} with {count(len(songs), 'song')}", songs),
            *_corrected(videos),
        ]
    there = compare(store, SERVICE, name)
    left_out = {video.file for video in videos if not video.video_id}
    new = [Path(file).stem for file in (*there.removed, *there.only_local) if file not in left_out]
    lost = [track.label for _id, track in there.added]
    gone = [Path(file).stem for file in there.removed_locally]
    return [
        *planned(f"add {count(len(new), 'song')} to {name} there", new),
        *planned(f"remove {count(len(gone), 'song')} from {name} there, as here", gone, deletes=True),
        *planned(f"remove {count(len(lost), 'song')} that only {name} there has", lost, deletes=True),
        *_corrected(videos),
    ]


def _corrected(videos: list[SongVideo]) -> list[Planned]:
    wrong = [f"{v.label}: {_video(v)}, instead of {v.was}" for v in videos if v.video_id and v.was]
    return planned(f"correct {count(len(wrong), 'video')}", wrong)


def _video(song: SongVideo) -> str:
    known = {"file": "from the file", "sync": "from a sync", "search": "found by a search"}
    return f"{WATCH}{song.video_id} ({known[song.origin]})" if song.origin else f"left out, {song.problem}"


def describe_videos(name: str, videos: list[SongVideo]) -> str:
    """The video of each song, or why it has none, for people."""
    return "\n".join([f"Videos of {name}:", *(f"    {song.label}: {_video(song)}" for song in videos)])
