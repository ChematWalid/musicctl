"""`tarab show TRACK`: tags, plays, playlists and the first lyrics of one track."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from ..core.damaged import DamagedFileError
from ..errors import TarabError, UsageError
from ..lyrics.files import read
from ..lyrics.origins import Origins, in_words
from ..lyrics.told import timed
from ..query.base import Run
from ..query.sources import library
from ..services.collections import album_artist_of, artists_of
from ..tagging.edit import Values, read_values
from .base import CommandSpec, Context, register

log = logging.getLogger("tarab")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `show`."""
    p.add_argument("track", help="Filename in Tracks/, or part of the name")
    p.add_argument("--lines", type=int, default=12, help="Lyric lines to show (default: 12)")


def _editable(path: Path) -> Values | None:
    """What `tag edit` can change, as it is in the file; None if its tags cannot be changed."""
    try:
        return read_values(path)
    except TarabError:
        return None


def _lyrics_from(ctx: Context, path: Path) -> str:
    """Who its lyrics are from. Damaged notes of that are no reason not to show the song."""
    try:
        return in_words(Origins(ctx.cfg.state_dir).of(path))
    except DamagedFileError as exc:
        log.warning("%s", exc)
        return ""


def run(ctx: Context) -> int:
    """Execute `show`."""
    state = Run(ctx.app)
    tracks = library(state)
    wanted = ctx.args.track.casefold()
    found = [t for t in tracks if t.filename == ctx.args.track] or [
        t for t in tracks if wanted in t.label.casefold()
    ]
    if not found:
        raise UsageError(f"No song matches '{ctx.args.track}'.")
    track, tags = found[0], state.ctx.tags_of(found[0])
    plays = state.ctx.plays_of(track)
    lyrics = state.ctx.lyrics.get(track.filename, "")
    state.close()
    path = ctx.cfg.tracks_dir / track.filename
    machine = bool(lyrics) and read(path).machine
    row = {
        "artist": track.artist,
        "title": track.title,
        "album": tags.album,
        "genre": tags.genre,
        "year": tags.year,
        "length": f"{track.duration // 60}:{track.duration % 60:02d}",
        "plays": plays.count if plays else 0,
        "playlists": state.ctx.playlists_of(track).splitlines(),
        "file": track.filename,
        "lyrics_by": "speech-to-text (may be wrong)" if machine else "",
    }
    extra = {
        "liked": track.filename in state.ctx.liked,
        "artists": list(artists_of(track)),
        "album_artist": album_artist_of(track) if tags.album else "",
        "tags": _editable(path),
        "lyrics_from": _lyrics_from(ctx, path),
    }
    text = [f"{k:<10} {', '.join(v) if isinstance(v, list) else v}" for k, v in row.items() if v]
    ctx.out.emit(
        row | extra | {"lyrics": lyrics, "timed": timed(path) if lyrics else []},
        "\n".join([*text, "", *lyrics.splitlines()[: ctx.args.lines or None]]).rstrip(),
    )
    return 0


COMMAND = register(
    CommandSpec("show", "Show tags, plays, playlists and lyrics of a song", configure, run, mutates=False)
)
