"""`musicctl auth`: log in to Spotify (spotDL OAuth) or YouTube Music (browser headers)."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..download.spotdl_env import find_spotdl
from ..services.ytmusic import run_auth as ytmusic_auth
from ..sources.spotify.auth import run_auth as spotify_auth
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `auth`."""
    p.add_argument("service", choices=["spotify", "ytmusic"], help="Service to log in to")
    source = p.add_mutually_exclusive_group()
    source.add_argument(
        "--clipboard", action="store_true", help="ytmusic: read the copied request headers from the clipboard"
    )
    source.add_argument(
        "--headers-file", type=Path, metavar="FILE", help="ytmusic: read the request headers from FILE"
    )


def run(ctx: Context) -> int:
    """Execute `auth` (interactive)."""
    if ctx.args.service == "spotify":
        return spotify_auth(find_spotdl(), ctx.cfg)
    return ytmusic_auth(ctx.cfg, headers_file=ctx.args.headers_file, from_clipboard=ctx.args.clipboard)


COMMAND = register(CommandSpec("auth", "Log in to Spotify or YouTube Music", configure, run, mutates=False))
