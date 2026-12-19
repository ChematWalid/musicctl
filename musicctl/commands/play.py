"""`musicctl play`: open a playlist in a player."""

from __future__ import annotations

import argparse

from ..errors import UsageError
from ..services.control import play, play_in_background
from ..services.player import PLAYERS, choose_player, player_command
from ..ui.picker import pick
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `play`."""
    p.add_argument("playlist", nargs="?", default="", help="Playlist (omit to pick with fzf)")
    p.add_argument(
        "--player", choices=sorted(PLAYERS), help="Player (default: [play] player, else the first installed)"
    )
    p.add_argument("--shuffle", action="store_true", help="Shuffle (mpv, vlc)")
    p.add_argument(
        "--background",
        action="store_true",
        help="Return at once, without a window; replaces what musicctl played before and pauses other players (see `musicctl player`)",
    )


def run(ctx: Context) -> int:
    """Execute `play` (blocks until the player exits, unless `--background`)."""
    name = ctx.args.playlist or next(iter(pick(ctx.store.names(), "playlist")), "")
    if not name:
        raise UsageError("Name a playlist to play.")
    resolved = ctx.store.resolve(name)
    ctx.store.load_required(resolved)
    player = choose_player(ctx.cfg, ctx.args.player or "")
    playlist, background = ctx.store.index_path(resolved), ctx.args.background
    cmd = player_command(player, str(playlist), ctx.args.shuffle, background)
    if ctx.dry_run:
        ctx.out.emit({"command": cmd}, " ".join(cmd))
        return 0
    if not background:
        return play(ctx.cfg, player, playlist, ctx.args.shuffle)
    play_in_background(ctx.cfg, player, playlist, ctx.args.shuffle)
    ctx.out.emit({"player": player}, f"Playing {resolved} in {player}.")
    return 0


COMMAND = register(
    CommandSpec(
        "play",
        "Play a playlist in mpv, cliamp, VLC or Audacious",
        configure,
        run,
        mutates=False,
        interactive=("*",),
        title=lambda args: f"Play {args.playlist or 'a playlist'}",
    )
)
