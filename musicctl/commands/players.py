"""`musicctl players`: list player sinks, or push every playlist to them."""

from __future__ import annotations

import argparse

from ..errors import EXIT_PARTIAL, UsageError
from ..sinks import SINKS, Sink, is_enabled
from ..ui.plural import count
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `players`."""
    p.add_argument(
        "action", nargs="?", choices=["list", "sync"], default="list", help="list (default) or sync"
    )
    p.add_argument(
        "--only",
        nargs="+",
        default=[],
        metavar="SINK",
        help="Limit sync to these sinks (also works for disabled ones)",
    )


def list_sinks(ctx: Context) -> int:
    """Print every registered sink with its state."""
    rows = [
        {"name": name, "enabled": is_enabled(sink, ctx.cfg), "description": sink.description}
        for name, sink in SINKS.items()
    ]
    text = "\n".join(f"{'on ' if r['enabled'] else 'off'}  {r['name']:<10} {r['description']}" for r in rows)
    ctx.out.emit(rows, text + "\n\nEnable/disable with [sinks.<name>] enabled = true|false in config.toml")
    return 0


def sync_sinks(ctx: Context) -> int:
    """Export every playlist to the chosen sinks, then refresh them. Returns 1 when one that was named did not."""
    unknown = [n for n in ctx.args.only if n not in SINKS.names()]
    if unknown:
        raise UsageError(f"Unknown sink: {', '.join(unknown)} (known: {', '.join(SINKS.names())})")
    sinks: list[Sink] = [SINKS.get(n) for n in ctx.args.only] or list(ctx.app.sinks)
    names = ctx.store.names()
    bar = ctx.steps()
    total = len(sinks) * len(names)
    for i, sink in enumerate(sinks):
        for j, name in enumerate(names, start=1):
            sink.export(ctx.cfg, name, ctx.store.load(name), ctx.dry_run)
            bar(i * len(names) + j, total, f"{sink.name}: {name}")
    bar.finish("Exported")
    result = {sink.name: sink.refresh(ctx.cfg, names, ctx.dry_run) for sink in sinks}
    ctx.out.emit(
        {"playlists": len(names), "sinks": result},
        f"Pushed {count(len(names), 'playlist')}: "
        + ", ".join(f"{k}={'ok' if v else 'not refreshed'}" for k, v in result.items()),
    )
    return EXIT_PARTIAL if ctx.args.only and not ctx.dry_run and not all(result.values()) else 0


def run(ctx: Context) -> int:
    """Execute `players`."""
    return sync_sinks(ctx) if ctx.args.action == "sync" else list_sinks(ctx)


COMMAND = register(
    CommandSpec(
        "players",
        "List player sinks or push all playlists to them",
        configure,
        run,
        mutates=False,
        without_library=("list",),
        title=lambda args: "Push every playlist to the players" if args.action == "sync" else "",
        kind="task",
    )
)
