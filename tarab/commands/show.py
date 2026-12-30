"""`musicctl show TRACK`: tags, plays, playlists and the first lyrics of one track."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from ..errors import MusicctlError, UsageError
from ..lyrics.files import read, read_words
from ..query.base import Run
from ..query.sources import library
from ..services.collections import album_artist_of, artists_of
from ..tagging.edit import Values, read_values
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `show`."""
    p.add_argument("track", help="Filename in Tracks/, or part of the name")
    p.add_argument("--lines", type=int, default=12, help="Lyric lines to show (default: 12)")


def _timed(path: Path) -> list[dict[str, Any]]:
    """
    The lyric lines with their times in seconds.

    Only measured times are told: a guess for each word would look like a fact.
    """
    return [
        {
            "start": line.ms / 1000,
            "end": line.end / 1000,
            "text": line.text,
            "words": [] if line.estimated else [{"start": w.ms / 1000, "text": w.text} for w in line.words],
        }
        for line in read_words(path)
    ]


def _editable(path: Path) -> Values | None:
    """What `tag edit` can change, as it is in the file; None if its tags cannot be changed."""
    try:
        return read_values(path)
    except MusicctlError:
        return None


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
    }
    text = [f"{k:<10} {', '.join(v) if isinstance(v, list) else v}" for k, v in row.items() if v]
    ctx.out.emit(
        row | extra | {"lyrics": lyrics, "timed": _timed(path) if lyrics else []},
        "\n".join([*text, "", *lyrics.splitlines()[: ctx.args.lines or None]]).rstrip(),
    )
    return 0


COMMAND = register(
    CommandSpec("show", "Show tags, plays, playlists and lyrics of a song", configure, run, mutates=False)
)
