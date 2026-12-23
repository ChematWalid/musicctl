"""All playlists with what is known of them, for `list` and everything else that shows playlists."""

from __future__ import annotations

from ..app import App
from ..core.playlist_info import Origins, Played, PlaylistInfo, playlist_info
from ..services.daily import daily_playlists
from ..smart.context import default_history
from ..smart.rules import filled_by_rules
from ..sync.state import SyncedPlaylists


def playlists_with_info(app: App, with_plays: bool = False) -> list[PlaylistInfo]:
    """Every playlist, by name. Only `with_plays` reads the history, which may take a while."""
    origins = Origins(
        daily={daily.name: daily.made_on for daily in daily_playlists(app.store)},
        smart=filled_by_rules(app.cfg),
        followed=SyncedPlaylists(app.cfg.state_dir).followed(),
    )
    return playlist_info(app.store, origins, _played(app) if with_plays else None)


def _played(app: App) -> dict[str, Played]:
    plays = app.context().file_plays(default_history(app.cfg), 0)
    return {file: Played(song.count, song.last_played.timestamp()) for file, song in plays.items()}
