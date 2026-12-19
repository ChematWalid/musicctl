"""`musicctl show TRACK`: tags, plays, playlists and the first lyrics of one track."""

from __future__ import annotations

import argparse

from ..errors import UsageError
from ..lyrics.files import read
from ..query.stages import Run, library
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `show`."""
    p.add_argument("track", help="Filename in Tracks/, or part of the name")
    p.add_argument("--lines", type=int, default=12, help="Lyric lines to show (default: 12)")


def run(ctx: Context) -> int:
    """Execute `show`."""
    state = Run(ctx.app)
    tracks = library(state)
    wanted = ctx.args.track.casefold()
    found = [t for t in tracks if t.filename == ctx.args.track] or [
        t for t in tracks if wanted in t.label.casefold()
    ]
    if not found:
        raise UsageError(f"No track matches '{ctx.args.track}'.")
    track, tags = found[0], state.ctx.tags_of(found[0])
    plays = state.ctx.plays_of(track)
    lyrics = state.ctx.lyrics.get(track.filename, "")
    state.close()
    machine = bool(lyrics) and read(ctx.cfg.tracks_dir / track.filename).machine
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
    text = [f"{k:<10} {', '.join(v) if isinstance(v, list) else v}" for k, v in row.items() if v]
    ctx.out.emit(
        row | {"lyrics": lyrics}, "\n".join([*text, "", *lyrics.splitlines()[: ctx.args.lines]]).rstrip()
    )
    return 0


COMMAND = register(
    CommandSpec("show", "Show tags, plays, playlists and lyrics of a track", configure, run, mutates=False)
)
