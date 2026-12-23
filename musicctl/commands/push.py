"""`musicctl push ytmusic`: create/replace playlists on your YouTube Music account."""

from __future__ import annotations

import argparse
from typing import Any

from ..errors import EXIT_PARTIAL, UsageError
from ..ops.push import push_changes
from ..services.ytmusic import PRIVACY_CHOICES, push_playlist
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `push`."""
    p.add_argument("service", choices=["ytmusic"], help="Where to push")
    p.add_argument("playlists", nargs="*", metavar="NAME", help="Playlists to push")
    p.add_argument("--all", action="store_true", help="Push every playlist")
    p.add_argument(
        "--privacy", choices=PRIVACY_CHOICES, default="PRIVATE", help="Privacy of newly created playlists"
    )


def _preview(ctx: Context, names: list[str]) -> int:
    results = [
        {"playlist": name, "tracks": len(ctx.store.load_required(name)), "pushed": 0, "not_found": 0}
        for name in names
    ]
    plan, bar = [], ctx.steps()
    for i, name in enumerate(names, start=1):
        bar(i, len(names), f"Comparing {name}")
        plan += push_changes(ctx.store, name, ctx.args.privacy)
    bar.finish("Comparison done")
    ctx.out.emit_plan({"service": ctx.args.service, "results": results}, plan)
    return 0


def run(ctx: Context) -> int:
    """Execute `push`. Returns 1 when some tracks were not found on the service."""
    names = ctx.store.names() if ctx.args.all else [ctx.store.resolve(n) for n in ctx.args.playlists]
    if not names:
        raise UsageError("Name the playlists to push, or pass --all.")
    if ctx.dry_run:
        return _preview(ctx, names)
    results: list[dict[str, Any]] = []
    for name in names:
        entries = ctx.store.load_required(name)
        bar = ctx.steps()
        pushed, missing = push_playlist(ctx.cfg, name, entries, ctx.args.privacy, progress=bar)
        bar.finish(f"{name} pushed")
        results.append({"playlist": name, "tracks": len(entries), "pushed": pushed, "not_found": missing})
    ctx.out.emit(
        {"service": ctx.args.service, "results": results},
        "\n".join(
            f"{r['playlist']}: pushed {r['pushed']}/{r['tracks']} ({r['not_found']} not found)"
            for r in results
        ),
    )
    return EXIT_PARTIAL if any(r["not_found"] for r in results) else 0


COMMAND = register(
    CommandSpec(
        "push",
        "Push playlists to YouTube Music (for Metrolist & co.)",
        configure,
        run,
        mutates=False,
        title=lambda args: f"Push {', '.join(args.playlists) or 'every playlist'} to {args.service}",
        kind="task",
    )
)
