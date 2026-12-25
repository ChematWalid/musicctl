"""`musicctl scrobble`: submit new local plays to ListenBrainz and/or Last.fm."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict

from ..core.lock import LibraryBusyError, library_lock
from ..errors import EXIT_PARTIAL, UsageError
from ..history.scrobble import scrobble
from ..smart.refresh import refresh_rules
from ..smart.rules import configured_rules
from ..ui.plural import count
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")

SCROBBLE_TARGETS = ("listenbrainz", "lastfm")


def add_targets(p: argparse.ArgumentParser) -> None:
    """`[TARGET ...]`."""
    p.add_argument(
        "targets",
        nargs="*",
        metavar="TARGET",
        help="listenbrainz and/or lastfm (default: every configured one)",
    )


def selected_targets(ctx: Context) -> list[str]:
    """Targets named on the command line. Raises `UsageError` for unknown ones."""
    unknown = [t for t in ctx.args.targets if t not in SCROBBLE_TARGETS]
    if unknown:
        raise UsageError(
            f"Unknown scrobble target: {', '.join(unknown)} (choose from {', '.join(SCROBBLE_TARGETS)})"
        )
    return list(ctx.args.targets)


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `scrobble`."""
    add_targets(p)
    p.add_argument(
        "--from", dest="source", default="cliamp", help="Local history provider to read (default: cliamp)"
    )


def refresh_smart_if_idle(ctx: Context) -> list[str]:
    """Rebuild smart playlists with fresh play counts, unless a sync holds the library (it rebuilds them itself)."""
    rules = configured_rules(ctx.cfg)
    if not rules or ctx.dry_run:
        return []
    try:
        with library_lock(ctx.cfg.state_dir, timeout=0):
            results = refresh_rules(ctx.cfg, ctx.store, rules)
    except LibraryBusyError:
        log.info("Library busy; smart playlists will be rebuilt by the running sync.")
        return []
    ctx.refresh([r.name for r in results])
    return [f"smart: rebuilt {count(len(results), 'playlist')}"]


def run(ctx: Context) -> int:
    """Execute `scrobble`. Returns 1 if any target failed (its plays stay queued)."""
    results = scrobble(ctx.cfg, selected_targets(ctx), source=ctx.args.source, dry_run=ctx.dry_run)
    lines = [
        f"{r.target}: {r.pending} pending, {r.submitted} submitted"
        + (f" (error: {r.error})" if r.error else "")
        for r in results
    ]
    lines += refresh_smart_if_idle(ctx)
    ctx.out.emit({"results": [asdict(r) for r in results]}, "\n".join(lines))
    return EXIT_PARTIAL if any(r.error for r in results) else 0


COMMAND = register(
    CommandSpec(
        "scrobble",
        "Submit new plays to ListenBrainz / Last.fm",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title="Submit new plays",
        kind="task",
    )
)
