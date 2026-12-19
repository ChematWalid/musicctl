"""`musicctl auth`: log in to Spotify (spotDL OAuth) or YouTube Music (browser headers)."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..download.spotdl_env import find_spotdl
from ..history.lastfm import finish_auth, start_auth
from ..services.ytmusic import run_auth as ytmusic_auth
from ..sources.spotify.auth import run_auth as spotify_auth
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `auth`."""
    p.add_argument("service", choices=["spotify", "ytmusic", "lastfm"], help="Service to log in to")
    p.add_argument(
        "--finish", action="store_true", help="lastfm: complete login after approving access in the browser"
    )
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
    if ctx.args.service == "lastfm":
        if ctx.args.finish:
            print(f"Last.fm authorised for {finish_auth(ctx.cfg)}.")
        else:
            print(
                f"Open this URL, approve access, then run `musicctl auth lastfm --finish`:\n{start_auth(ctx.cfg)}"
            )
        return 0
    return ytmusic_auth(ctx.cfg, headers_file=ctx.args.headers_file, from_clipboard=ctx.args.clipboard)


COMMAND = register(
    CommandSpec(
        "auth",
        "Log in to Spotify, YouTube Music or Last.fm",
        configure,
        run,
        mutates=False,
        interactive=("*",),
    )
)
