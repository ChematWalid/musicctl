"""What a push to YouTube Music would change there."""

from __future__ import annotations

from pathlib import Path

from ..core.store import PlaylistStore
from ..remotes import load_base
from ..services.ytmusic import PushState, require_auth
from ..ui.planned import Planned, planned
from ..ui.plural import count
from .pull import compare

SERVICE = "ytmusic"


def push_changes(store: PlaylistStore, name: str, privacy: str) -> list[Planned]:
    """
    What pushing the playlist `name` would change; reads its copy on the service.

    Raises:
        MusicctlError: Without a login, or if the copy cannot be read.
    """
    state_dir = store.cfg.state_dir
    require_auth(store.cfg)
    if not (PushState(state_dir).playlists.get(name) or load_base(state_dir, SERVICE, name).id):
        songs = [entry.label for entry in store.load(name)]
        return [
            Planned(f"create the {privacy.lower()} playlist {name} with {count(len(songs), 'song')}", songs)
        ]
    there = compare(store, SERVICE, name)
    new = [Path(file).stem for file in (*there.removed, *there.only_local)]
    lost = [track.label for _id, track in there.added]
    gone = [Path(file).stem for file in there.removed_locally]
    return [
        *planned(f"add {count(len(new), 'song')} to {name} there", new),
        *planned(f"remove {count(len(gone), 'song')} from {name} there, as here", gone, deletes=True),
        *planned(f"remove {count(len(lost), 'song')} that only {name} there has", lost, deletes=True),
    ]
