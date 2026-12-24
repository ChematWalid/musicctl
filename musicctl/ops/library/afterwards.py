"""What else has to know that the library is somewhere else."""

from __future__ import annotations

import logging

from ...app import App
from ...errors import MusicctlError
from ...remotes import REMOTES
from ...services import last_played
from ...services.player import started_players
from .plan import Plan

log = logging.getLogger("musicctl")


def tell_players(app: App, plan: Plan) -> list[str]:
    """
    Have every player use the songs in their new place; returns what the user should know.

    Doing it twice changes nothing. A player that does not work is a warning: the library is in order. A
    service has songs of its own.
    """
    notes = _stop_music(app)
    last_played.move_songs(app.cfg.state_dir, plan.old_tracks, plan.tracks)
    names = app.store.names()
    for sink in app.sinks:
        if sink.name in REMOTES.names():
            continue
        try:
            for name in names:
                sink.export(app.cfg, name, app.store.load(name), False)
            sink.refresh(app.cfg, names, False)
        except (MusicctlError, OSError) as exc:
            log.warning(
                "%s still knows the old place of the songs: %s",
                sink.name,
                exc,
                extra={"action": "refresh_players"},
            )
    if app.cfg.mpd_playlists_dir is not None:
        notes.append(f"MPD needs the new folder too: music_directory in mpd.conf is {plan.tracks} now.")
    return notes


def _stop_music(app: App) -> list[str]:
    """What plays has the old paths in its list, and would fail at the next song."""
    playing = [player for player in started_players(app.cfg) if not player.preview]
    for player in playing:
        try:
            player.terminate()
        except MusicctlError as exc:
            log.warning("%s", exc)
    return ["The music was stopped, as its songs have moved. Play goes on where it was."] if playing else []
