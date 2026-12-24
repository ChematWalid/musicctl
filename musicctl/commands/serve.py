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
    p.add_argument(
        "--with-stdin",
        action="store_true",
        help="Stop as soon as the input closes: with the program that started it, however that ends",
    )


def run(ctx: Context) -> int:
    """
    Execute `serve` (until SIGTERM, Ctrl+C or the end of the input).

    `server` is imported here, since it needs the parser, which needs this module.
    """
    from ..server import serve

    args = ctx.args
    serve(ctx.cfg, args.host, args.port, dry_run=ctx.dry_run, with_stdin=args.with_stdin)
    return 0


COMMAND = register(
    CommandSpec(
        "serve",
        "Answer JSON-RPC requests on localhost with the library kept in memory (runs until stopped)",
        configure,
        run,
        mutates=False,
        without_settings=("*",),
        without_library=("*",),
        interactive=("*",),
    )
)
