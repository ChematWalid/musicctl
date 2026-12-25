"""All playlists with what is known of them, for `list` and everything else that shows playlists."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from ..app import App
from ..core.playlist_info import Origins, Played, PlaylistInfo, playlist_info
from ..services.daily import daily_playlists
from ..smart.rules import filled_by_rules
from ..sync.state import SyncedPlaylists

if TYPE_CHECKING:
    from ..history.stats import FilePlays


def playlists_with_info(app: App, plays: Mapping[str, FilePlays] | None = None) -> list[PlaylistInfo]:
    """Every playlist, by name. `plays` of the library's files give theirs."""
    origins = Origins(
        daily={daily.name: daily.made_on for daily in daily_playlists(app.store)},
        smart=filled_by_rules(app.cfg),
        followed=SyncedPlaylists(app.cfg.state_dir).followed(),
    )
    if plays is None:
        return playlist_info(app.store, origins)
    played = {file: Played(song.count, song.last_played.timestamp()) for file, song in plays.items()}
    return playlist_info(app.store, origins, played)


def all_plays(app: App) -> Mapping[str, FilePlays]:
    """The plays by file. Reads the history, which may take a while."""
    from ..smart.context import default_history

    return app.context().file_plays(default_history(app.cfg), 0)
