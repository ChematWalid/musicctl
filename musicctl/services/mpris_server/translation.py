"""What a `Status` is in the words of MPRIS."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from dbus_fast import Variant

from ..control import Status
from ..control.mpris import LOOPS

NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"
SECOND = 1_000_000
"""MPRIS counts microseconds."""
STATES = {"playing": "Playing", "paused": "Paused", "stopped": "Stopped"}


def to_mpris(now: Status, tracks_dir: Path, art: Path | None = None) -> dict[str, Any]:
    """
    The properties of `org.mpris.MediaPlayer2.Player` that change, except the position.

    On the first song, `Previous` leads to the beginning of that song.
    """
    song = now.state != "stopped"
    return {
        "PlaybackStatus": STATES[now.state],
        "LoopStatus": next((name for name, repeat in LOOPS.items() if repeat == now.repeat), "None"),
        "Shuffle": now.shuffle not in (None, "off"),
        "Volume": 1.0 if now.volume is None else now.volume / 100,
        "Metadata": _metadata(now, tracks_dir, art),
        "CanGoNext": song and now.has_next is not False,
        "CanGoPrevious": song and (now.has_previous is not False or now.can_seek),
        "CanPlay": song,
        "CanPause": song,
        "CanSeek": now.can_seek,
    }


def _metadata(now: Status, tracks_dir: Path, art: Path | None) -> dict[str, Variant]:
    if now.state == "stopped":
        return {"mpris:trackid": Variant("o", NO_TRACK)}
    ident = hashlib.sha256(repr(now.track).encode()).hexdigest()[:16]
    file = (tracks_dir / now.file).absolute().as_uri() if now.file else now.url
    found = {
        "mpris:trackid": Variant("o", f"/org/musicctl/track/{ident}"),
        "mpris:length": Variant("x", round(now.duration * SECOND)) if now.duration else None,
        "mpris:artUrl": Variant("s", art.absolute().as_uri()) if art else None,
        "xesam:title": Variant("s", now.title) if now.title else None,
        "xesam:artist": Variant("as", [now.artist]) if now.artist else None,
        "xesam:album": Variant("s", now.album) if now.album else None,
        "xesam:url": Variant("s", file) if file else None,
    }
    return {name: value for name, value in found.items() if value is not None}
