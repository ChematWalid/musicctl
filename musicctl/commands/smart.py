"""`musicctl smart`: list, preview or rebuild rule-based playlists."""

from __future__ import annotations

import argparse
import logging

from ..core.lock import library_lock
from ..errors import UsageError
from ..smart.engine import EvalContext, evaluate
from ..smart.refresh import configured_rules, refresh_rules
from ..smart.rules import SmartRule
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `smart`."""
    p.add_argument("action", choices=["list", "preview", "refresh"], nargs="?", default="list")
    p.add_argument("names", nargs="*", metavar="NAME", help="Smart playlist(s) (default: all)")
    p.add_argument("--no-refresh", action="store_true", help="Skip refreshing players after rebuilding")


def _select(ctx: Context) -> list[SmartRule]:
    rules = configured_rules(ctx.cfg)
    if not ctx.args.names:
        return rules
    by_name = {r.name.casefold(): r for r in rules}
    missing = [n for n in ctx.args.names if n.casefold() not in by_name]
    if missing:
        raise UsageError(
            f"No smart playlist named {', '.join(missing)} (defined: {', '.join(r.name for r in rules) or 'none'})"
        )
    return [by_name[n.casefold()] for n in ctx.args.names]


def run(ctx: Context) -> int:
    """Execute `smart`."""
    rules = _select(ctx)
    if ctx.args.action == "list" and not rules:
        log.info('No smart playlists. Add [smart."Name"] tables to config.toml.')
    if ctx.args.action == "list":
        rows = [{"name": r.name, "sort": r.sort, "limit": r.limit} for r in rules]
        ctx.out.emit(
            rows,
            "\n".join(r.name for r in rules),
        )
        return 0
    if ctx.args.action == "preview":
        bar = ctx.steps()
        ectx = EvalContext(ctx.cfg, ctx.store, progress=bar)
        previews = {r.name: [c.label for c in evaluate(r, ectx)] for r in rules}
        bar.finish("Tags ready")
        ectx.save()
        text = "\n".join(
            f"{name} ({len(labels)}):\n" + "\n".join(f"  {label}" for label in labels[:30])
            for name, labels in previews.items()
        )
        ctx.out.emit(previews, text)
        return 0
    if ctx.dry_run:
        results = refresh_rules(ctx.cfg, ctx.store, rules, dry_run=True, progress=ctx.steps())
    else:
        with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
            results = refresh_rules(ctx.cfg, ctx.store, rules, progress=ctx.steps())
    ctx.refresh([r.name for r in results])
    ctx.out.emit([vars(r) for r in results], "\n".join(f"{r.name}: {r.tracks} track(s)" for r in results))
    return 0


COMMAND = register(
    CommandSpec(
        "smart", "List, preview or rebuild smart (rule-based) playlists", configure, run, mutates=False
    )
)
