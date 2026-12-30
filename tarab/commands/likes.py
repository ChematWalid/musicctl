"""`musicctl like`, `unlike` and `liked`: the songs that the user likes."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..core.liked import liked_name
from ..errors import MusicctlError
from ..ops.likes import Wish, change
from ..services.control import status
from .args import add_no_refresh
from .base import CommandSpec, Context, register


def _files(p: argparse.ArgumentParser) -> None:
    p.add_argument("files", nargs="*", metavar="FILE", help="Filenames in Tracks/ (default: what plays now)")
    add_no_refresh(p)


def _configure_like(p: argparse.ArgumentParser) -> None:
    _files(p)
    p.add_argument("--toggle", action="store_true", help="Unlike those that are liked already")


def _current(ctx: Context) -> str:
    """The file of the song in the player."""
    now = status(ctx.cfg)
    if now.title is None:
        raise MusicctlError("Nothing is playing: name a file, or play something first.")
    if now.file is None:
        what = f"'{now.artist} - {now.title}'" if now.artist else f"'{now.title}'"
        playlist = liked_name(ctx.store)
        raise MusicctlError(
            f"{what} is not in your library. It can be added to {playlist!r}.", action="add_song"
        )
    return now.file


def _run(ctx: Context, wish: Wish) -> int:
    done = change(ctx.app, ctx.args.files or [_current(ctx)], wish, ctx.dry_run)
    if done.liked or done.unliked:
        ctx.refresh([done.playlist])
    lines = [f"Liked: {file}" for file in done.liked] + [f"No longer liked: {file}" for file in done.unliked]
    nothing = "It was not liked." if wish == "unlike" else "It is liked already."
    ctx.out.emit(asdict(done), "\n".join(lines) or nothing)
    return 0


def run_like(ctx: Context) -> int:
    """Execute `like`."""
    return _run(ctx, "toggle" if ctx.args.toggle else "like")


def run_unlike(ctx: Context) -> int:
    """Execute `unlike`."""
    return _run(ctx, "unlike")


def run_liked(ctx: Context) -> int:
    """Execute `liked`."""
    name = liked_name(ctx.store)
    entries = ctx.store.load(name)
    text = "\n".join(f"{i:4d}. {entry.label}" for i, entry in enumerate(entries, 1))
    data = {"playlist": name, "files": list(dict.fromkeys(entry.filename for entry in entries))}
    ctx.out.emit(data, text or "No song is liked yet: musicctl like")
    return 0


def _songs(args: argparse.Namespace) -> str:
    return ", ".join(args.files) or "the song that plays"


for _spec in (
    CommandSpec(
        "like",
        "Like songs, or the one that plays: they go into the playlist of liked songs",
        _configure_like,
        run_like,
        title=lambda args: f"{'Like or unlike' if args.toggle else 'Like'} {_songs(args)}",
    ),
    CommandSpec(
        "unlike",
        "Take songs, or the one that plays, out of the liked ones",
        _files,
        run_unlike,
        title=lambda args: f"Unlike {_songs(args)}",
    ),
    CommandSpec("liked", "List the liked songs", lambda p: None, run_liked, mutates=False),
):
    register(_spec)
