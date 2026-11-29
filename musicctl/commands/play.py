"""`musicctl play`: open a playlist in a player."""

from __future__ import annotations

import argparse
import shutil
import subprocess

from ..errors import UsageError
from ..ui.picker import pick
from .base import CommandSpec, Context, register

PLAYERS: dict[str, list[str]] = {
    "mpv": ["mpv", "--no-video", "--playlist={file}"],
    "cliamp": ["cliamp", "{file}"],
    "vlc": ["vlc", "{file}"],
    "audacious": ["audacious", "{file}"],
}
SHUFFLE_FLAGS = {"mpv": ["--shuffle"], "vlc": ["--random"]}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `play`."""
    p.add_argument("playlist", nargs="?", default="", help="Playlist (omit to pick with fzf)")
    p.add_argument(
        "--player", choices=sorted(PLAYERS), help="Player (default: [play] player, else the first installed)"
    )
    p.add_argument("--shuffle", action="store_true", help="Shuffle (mpv, vlc)")


def choose_player(ctx: Context) -> str:
    """Requested, configured, or first installed player."""
    wanted = ctx.args.player or ctx.cfg.section("play").get("player")
    if wanted:
        return str(wanted)
    for name in PLAYERS:
        if shutil.which(PLAYERS[name][0]):
            return name
    raise UsageError(f"No supported player installed ({', '.join(PLAYERS)}).")


def run(ctx: Context) -> int:
    """Execute `play` (blocks until the player exits)."""
    name = ctx.args.playlist or next(iter(pick(ctx.store.names(), "playlist")), "")
    if not name:
        raise UsageError("Name a playlist to play.")
    resolved = ctx.store.resolve(name)
    ctx.store.load_required(resolved)
    player = choose_player(ctx)
    file = str(ctx.store.index_path(resolved))
    cmd = [part.format(file=file) for part in PLAYERS[player]] + (
        SHUFFLE_FLAGS.get(player, []) if ctx.args.shuffle else []
    )
    if ctx.dry_run:
        ctx.out.emit({"command": cmd}, " ".join(cmd))
        return 0
    return subprocess.run(cmd, check=False).returncode


COMMAND = register(
    CommandSpec("play", "Play a playlist in mpv, cliamp, VLC or Audacious", configure, run, mutates=False)
)
