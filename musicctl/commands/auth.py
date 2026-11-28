"""`musicctl auth`: log in to Spotify (spotDL OAuth) or YouTube Music (browser headers)."""

from __future__ import annotations

import argparse

from ..download.spotdl_env import find_spotdl
from ..services.ytmusic import run_auth as ytmusic_auth
from ..sources.spotify.auth import run_auth as spotify_auth
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `auth`."""
    p.add_argument("service", choices=["spotify", "ytmusic"], help="Service to log in to")


def run(ctx: Context) -> int:
    """Execute `auth` (interactive)."""
    if ctx.args.service == "spotify":
        return spotify_auth(find_spotdl(), ctx.cfg)
    return ytmusic_auth(ctx.cfg)


COMMAND = register(CommandSpec("auth", "Log in to Spotify or YouTube Music", configure, run, mutates=False))
