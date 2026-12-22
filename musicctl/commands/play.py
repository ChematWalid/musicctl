"""`musicctl play`: open a playlist in a player."""

from __future__ import annotations

import argparse
import os
from dataclasses import replace

from ..core.models import PlaylistEntry
from ..errors import MusicctlError, UsageError
from ..services.control import play, play_in_background
from ..services.last_played import Place, place_in, resumable
from ..services.player import PLAYERS, choose_player, player_command
from ..ui.picker import pick
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `play`."""
    p.add_argument("playlist", nargs="?", default="", help="Playlist (omit to pick with fzf)")
    p.add_argument(
        "--player", choices=sorted(PLAYERS), help="Player (default: [play] player, else the first installed)"
    )
    p.add_argument("--shuffle", action="store_true", help="In random order")
    p.add_argument("--start", type=int, metavar="N", help="Begin with the N-th song (from 1)")
    p.add_argument("--resume", action="store_true", help="Go on where the last list stopped")
    p.add_argument(
        "--background",
        action="store_true",
        help="Return at once, without a window; replaces what musicctl played before and pauses other players (see `musicctl player`)",
    )


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for options that contradict `--resume`."""
    if args.resume and (args.playlist or args.shuffle or args.start is not None):
        raise UsageError("--resume goes on with the last list: it takes no playlist, --start or --shuffle.")


def _chosen(ctx: Context) -> tuple[str, str, Place]:
    """What to play: its name, its file and the place to begin."""
    if ctx.args.resume:
        place = resumable(ctx.cfg.state_dir)
        if place is None:
            raise MusicctlError("There is nothing to go on with: play something first.")
        return place.songs()[place.position - 1].label, "Selection.m3u8", place
    name = ctx.args.playlist or next(iter(pick(ctx.store.names(), "playlist")), "")
    if not name:
        raise UsageError("Name a playlist to play.")
    resolved = ctx.store.resolve(name)

    def absolute(song: PlaylistEntry) -> PlaylistEntry:
        if "://" in song.path_str:
            return song
        return replace(song, path_str=os.path.normpath(ctx.store.root.absolute() / song.path_str))

    songs = [absolute(song) for song in ctx.store.load_required(resolved)]
    return resolved, str(ctx.store.index_path(resolved)), place_in(songs, ctx.args.start, ctx.args.shuffle)


def run(ctx: Context) -> int:
    """Execute `play` (blocks until the player exits, unless `--background`)."""
    check(ctx.args)
    name, file, place = _chosen(ctx)
    player, background = choose_player(ctx.cfg, ctx.args.player or ""), ctx.args.background
    if ctx.dry_run:
        cmd = player_command(player, file, place.position, background)
        ctx.out.emit({"command": cmd}, " ".join(cmd))
        return 0
    if not background:
        return play(ctx.cfg, player, place.text, place.position, place.seconds)
    play_in_background(ctx.cfg, player, place.text, place.position, place.seconds)
    ctx.out.emit({"player": player}, f"Playing {name} in {player}.")
    return 0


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
        title=lambda args: f"Play {args.playlist or 'a playlist'}",
    )
)
