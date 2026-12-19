"""`musicctl serve`: answer JSON-RPC requests on localhost, with the library kept in memory."""

from __future__ import annotations

import argparse

from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `serve`."""
    p.add_argument(
        "--host", default="127.0.0.1", help="Address to listen on (default: 127.0.0.1, this computer only)"
    )
    p.add_argument("--port", type=int, default=8765, help="Port (default: 8765; 0 picks a free one)")


def run(ctx: Context) -> int:
    """Execute `serve` (until SIGTERM or Ctrl+C)."""
    from ..server import serve  # it needs the CLI parser, which needs this module

    serve(ctx.cfg, ctx.args.host, ctx.args.port, dry_run=ctx.dry_run)
    return 0


COMMAND = register(
    CommandSpec(
        "serve",
        "Answer JSON-RPC requests on localhost with the library kept in memory (runs until stopped)",
        configure,
        run,
        mutates=False,
        interactive=("*",),
    )
)
