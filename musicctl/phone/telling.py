"""What the phone tells: songs that are liked or no longer, and songs that were heard. The only things it can write."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from ..core.lock import library_lock
from ..history.base import Play
from ..history.phone import PHONE
from ..ops.library.folders import refuse_missing
from ..ops.likes import Wish, change
from ..smart.context import Candidate
from .answers import Data
from .asked import Asked
from .refusal import MISSING, NOT_ALLOWED, Refusal
from .shapes import songs_shape

BUSY_SECONDS = 10.0
"""How long an app waits for another change to end before it is told so."""
OTHER_KINDS = ("albumId", "artistId")
FIRST_YEAR = datetime(2000, 1, 1, tzinfo=UTC)
"""No phone played a song before; a time like that is none."""


def _songs(asked: Asked) -> list[Candidate]:
    """All that are named; one that is not known refuses the whole request."""
    catalogue = asked.library.now()
    idents = asked.params.every("id")
    if not idents:
        raise Refusal(MISSING, "Required parameter is missing: id")
    return [catalogue.song(ident) for ident in idents]


def _wish(asked: Asked, wish: Wish) -> Data:
    if any(asked.params.every(kind) for kind in OTHER_KINDS):
        raise Refusal(NOT_ALLOWED, "Only songs can be liked.")
    files = [song.filename for song in _songs(asked)]
    app = asked.library.app
    refuse_missing(app.cfg)
    with library_lock(app.cfg.state_dir, timeout=BUSY_SECONDS):
        done = change(app, files, wish)
    if done.liked or done.unliked:
        asked.library.players.tell(done.playlist)
    asked.library.forget()
    return {}


def star(asked: Asked) -> Data:
    """`star`"""
    return _wish(asked, "like")


def unstar(asked: Asked) -> Data:
    """`unstar`"""
    return _wish(asked, "unlike")


def starred(asked: Asked) -> Data:
    """`getStarred2`. Albums and artists cannot be liked."""
    catalogue = asked.library.now()
    songs = [song for song in catalogue.songs.values() if song.filename in catalogue.liked]
    newest = sorted(songs, key=lambda song: -song.added)
    return {"starred2": {"artist": [], "album": [], "song": songs_shape(newest, catalogue)}}


def _began(milliseconds: str) -> datetime:
    """When a song was heard; now, when the app does not say it or its clock is wrong."""
    now = datetime.now(UTC)
    if not (milliseconds.isascii() and milliseconds.isdigit()) or int(milliseconds[:15]) > time.time() * 1000:
        return now
    told = datetime.fromtimestamp(int(milliseconds[:15]) / 1000, UTC)
    return told if told >= FIRST_YEAR else now


def scrobble(asked: Asked) -> Data:
    """`scrobble`. With `submission=false` a song only begins, which is no play yet."""
    songs = _songs(asked)
    if asked.params.get("submission", "true").lower() == "false":
        return {}
    cfg = asked.library.app.cfg
    times = asked.params.every("time")[: len(songs)]
    for song, told in zip(songs, [*times, *[""] * (len(songs) - len(times))], strict=True):
        path = str(cfg.tracks_dir / song.filename)
        PHONE.record(cfg, Play(_began(told), song.artist, song.title, path, song.duration))
    return {}
