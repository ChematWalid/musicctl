"""`musicctl scrobble`: submit new local plays to ListenBrainz and/or Last.fm."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..errors import EXIT_PARTIAL, UsageError
from ..history.scrobble import scrobble
from .base import CommandSpec, Context, register

SCROBBLE_TARGETS = ("listenbrainz", "lastfm")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `scrobble`."""
    p.add_argument(
        "targets",
        nargs="*",
        metavar="TARGET",
        help="listenbrainz and/or lastfm (default: every configured one)",
    )
    p.add_argument(
        "--from", dest="source", default="cliamp", help="Local history provider to read (default: cliamp)"
    )


def run(ctx: Context) -> int:
    """Execute `scrobble`. Returns 1 if any target failed (its plays stay queued)."""
    unknown = [t for t in ctx.args.targets if t not in SCROBBLE_TARGETS]
    if unknown:
        raise UsageError(
            f"Unknown scrobble target(s): {', '.join(unknown)} (choose from {', '.join(SCROBBLE_TARGETS)})"
        )
    results = scrobble(ctx.cfg, list(ctx.args.targets), source=ctx.args.source, dry_run=ctx.dry_run)
    lines = [
        f"{r.target}: {r.pending} pending, {r.submitted} submitted"
        + (f" (error: {r.error})" if r.error else "")
        for r in results
    ]
    ctx.out.emit({"results": [asdict(r) for r in results]}, "\n".join(lines))
    return EXIT_PARTIAL if any(r.error for r in results) else 0


COMMAND = register(
    CommandSpec("scrobble", "Submit new plays to ListenBrainz / Last.fm", configure, run, mutates=False)
)
