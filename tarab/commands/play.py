"""`musicctl play`: open a playlist in a player."""

from __future__ import annotations

import argparse
import os
from dataclasses import replace

from ..core.models import PlaylistEntry
from ..download.providers import video_url
from ..errors import MusicctlError, UsageError
from ..query import playing
from ..services import suggestions
from ..services.control import preview
from ..services.last_played import resumable
from ..services.place import SHUFFLES, Place, Source
from ..services.player import PLAYERS, choose_player, player_command
from ..ui.picker import pick
from ..ui.plural import count
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `play`."""
    p.add_argument("playlist", nargs="?", default="", help="Playlist (omit to pick with fzf)")
    p.add_argument(
        "--player", choices=sorted(PLAYERS), help="Player (default: [play] player, else the first installed)"
    )
    p.add_argument(
        "--url",
        nargs="+",
        default=[],
        metavar="URL",
        help="Listen to YouTube songs without saving them; what played before waits, and `player resume` goes "
        "on with it",
    )
    p.add_argument("--resume", action="store_true", help="Go on where the last list stopped")
    playing.add_options(p)


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """
    Raises `UsageError` for options that contradict each other.

    In `play --shuffle Liked`, the word after the option is the playlist.
    """
    if args.shuffle not in (None, *SHUFFLES) and not args.playlist:
        args.playlist, args.shuffle = args.shuffle, "on"
    playing.check_options(args)
    others = args.playlist or args.shuffle or args.start is not None or args.next or args.queue or args.source
    if args.url and (args.resume or args.player not in (None, "mpv") or _more_than_start(args)):
        raise UsageError("--url plays in mpv, and takes only --start and --background.")
    if args.resume and others:
        raise UsageError("--resume goes on with the last list: it takes no playlist, and only --background.")


def _more_than_start(args: argparse.Namespace) -> bool:
    return any((args.playlist, args.shuffle, args.song, args.next, args.queue, args.source))


def _preview(ctx: Context) -> int:
    urls = [video_url(url) for url in ctx.args.url]
    names = {song.url: song.label for song in suggestions.last(ctx.cfg.state_dir)}
    songs = [(url, names.get(url, "")) for url in urls]
    url, label = songs[min(max(ctx.args.start or 1, 1), len(songs)) - 1]
    label = label or url
    if ctx.dry_run:
        ctx.out.emit({"player": "mpv", "url": urls}, f"Would play {label} in mpv.")
        return 0
    code = preview(ctx.cfg, songs, ctx.args.start, ctx.args.background)
    if ctx.args.background:
        ctx.out.emit({"player": "mpv", "url": urls}, f"Playing {label} in mpv, without saving it.")
    return code


def _songs(ctx: Context, name: str) -> list[PlaylistEntry]:
    """The entries of a playlist, with absolute paths."""
    root = ctx.store.root.absolute()
    return [
        s if "://" in s.path_str else replace(s, path_str=os.path.normpath(root / s.path_str))
        for s in ctx.store.load_required(name)
    ]


def _resume(ctx: Context) -> int:
    place = resumable(ctx.cfg.state_dir)
    if place is None:
        raise MusicctlError("There is nothing to go on with: play something first.")
    return _play(ctx, place.current.label, "Selection.m3u8", playing.resumed(ctx.app, place))


def _play(ctx: Context, name: str, file: str, place: Place) -> int:
    if ctx.dry_run:
        player = choose_player(ctx.cfg, ctx.args.player or "")
        cmd = player_command(player, file, place.position, ctx.args.background)
        ctx.out.emit({"command": cmd}, " ".join(cmd))
        return 0
    player, code = playing.start(ctx.app, ctx.args, place)
    if ctx.args.background:
        ctx.out.emit({"player": player}, f"Playing {name} in {player}.")
    return code


def run(ctx: Context) -> int:
    """Execute `play` (blocks until the player exits, unless `--background`)."""
    check(ctx.args)
    if ctx.args.url:
        return _preview(ctx)
    if ctx.args.resume:
        return _resume(ctx)
    name = ctx.args.playlist or next(iter(pick(ctx.store.names(), "playlist")), "")
    if not name:
        raise UsageError("Name a playlist to play.")
    name = ctx.store.resolve(name)
    songs = _songs(ctx, name)
    if not songs:
        raise UsageError(f"{name} is empty.")
    if not ctx.dry_run and playing.queued(ctx.app, ctx.args, songs):
        ctx.out.emit({"queued": len(songs)}, f"Added to the queue: {count(len(songs), 'song')}.")
        return 0
    place = playing.place_for(ctx.app, ctx.args, songs, Source("playlist", name))
    return _play(ctx, name, str(ctx.store.index_path(name)), place)


COMMAND = register(
    CommandSpec(
        "play",
        "Play a playlist in mpv, cliamp, VLC or Audacious",
        configure,
        run,
        mutates=False,
        interactive=("*",),
        check=check,
        kind="playback",
        title=lambda args: "Listen to a song" if args.url else f"Play {args.playlist or 'a playlist'}",
    )
)
