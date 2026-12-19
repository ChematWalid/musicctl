"""`musicctl query "SOURCE | FILTER | ACTION"`, also reachable as `musicctl "SOURCE | ..."`."""

from __future__ import annotations

import argparse

from ..query.expr import FIELDS
from ..query.stages import STAGES, Run, execute
from ..query.text import track_table
from .args import add_no_refresh
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `query`."""
    p.add_argument(
        "text", nargs="*", metavar="PIPELINE", help="e.g. 'list Liked | where genre:rap | add Rap'"
    )
    add_no_refresh(p)


def reference() -> str:
    """Every stage and filter field, with one line of help each."""
    lines = ["Stages (details: musicctl query 'STAGE --help'):"]
    lines += [f"  {name:<10} {s.kind:<7} {s.help}" for name, s in STAGES.items()]
    lines += ["", "Fields for `where` and `list --where`:"]
    lines += [f"  {name:<12} {f.kind:<7} {f.help}" for name, f in FIELDS.items()]
    return "\n".join(lines)


def run(ctx: Context) -> int:
    """Execute `query`."""
    text = " ".join(ctx.args.text)
    if not text.strip():
        stages = {n: s.help for n, s in STAGES.items()}
        ctx.out.emit({"stages": stages, "fields": {n: f.help for n, f in FIELDS.items()}}, reference())
        return 0
    state = Run(
        ctx.app,
        dry_run=ctx.dry_run,
        refresh=not ctx.args.no_refresh,
        lock_timeout=ctx.args.lock_timeout,
        show_progress=ctx.out.shows_progress,
        progress=ctx.steps(),
    )
    tracks = execute(text, state)
    state.close()
    rows, table = track_table(tracks)
    message = "\n".join(state.messages) if state.reports else table
    ctx.out.emit({"tracks": rows, "actions": state.reports}, message)
    return state.exit_code


COMMAND = register(
    CommandSpec(
        "query",
        "Run a pipeline such as 'recommend --genre rap | add Liked' (no text: list stages and fields)",
        configure,
        run,
        aliases=("q",),
        mutates=False,  # actions take the lock themselves
    )
)
