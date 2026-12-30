"""`musicctl history`: recent plays from any history provider, and importing those of Spotify."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..core.merged import merged_files
from ..core.positions import at_least_one
from ..errors import UsageError
from ..history import DEFAULT, HISTORY
from ..history.imported import import_files
from ..history.stats import played_files
from ..ui.plural import count
from .args import add_history_source, history_source
from .base import CommandSpec, Context, register

IMPORT = "import"


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `history`."""
    p.add_argument(
        "action", nargs="?", choices=[IMPORT], help="Read plays from files instead of showing them"
    )
    p.add_argument(
        "files",
        nargs="*",
        type=Path,
        metavar="FILE",
        help="The “Extended streaming history” that Spotify sends on request: the ZIP, or JSON files from it",
    )
    add_history_source(p)
    p.add_argument(
        "-l", "--limit", type=at_least_one, default=20, help="How many recent plays to show (default: 20)"
    )


def _import(ctx: Context) -> int:
    if not ctx.args.files:
        raise UsageError("Name the file from Spotify, my_spotify_data.zip.", action="import_history")
    done = import_files(ctx.cfg, [path.expanduser() for path in ctx.args.files], ctx.dry_run)
    first, last = (t.astimezone().isoformat() if t else None for t in (done.first, done.last))
    period = f" ({first[:10]} to {last[:10]})" if first and last else ""
    ctx.out.emit(
        {
            "plays": done.plays,
            "added": done.added,
            "first": first,
            "last": last,
        },
        f"{count(done.added, 'new play')} of {done.plays}{period}",
    )
    return 0


def run(ctx: Context) -> int:
    """Execute `history`."""
    if ctx.args.action == IMPORT:
        return _import(ctx)
    source = history_source(ctx)
    plays = HISTORY.get(source).plays(ctx.cfg)[-ctx.args.limit :][::-1]
    files = played_files(plays, ctx.cfg.tracks_dir, merged_files(ctx.cfg))
    rows = [
        {
            "played_at": p.played_at.astimezone().isoformat(),
            "artist": p.artist,
            "title": p.title,
            "player": p.player,
            "file": file,
            "heard": p.heard,
            "estimated": p.estimated,
            "source": p.source or None,
        }
        for p, file in zip(plays, files, strict=True)
    ]
    text = "\n".join(f"{p.played_at.astimezone():%Y-%m-%d %H:%M}  {p.label}" for p in plays) or (
        "No plays are recorded yet." if source == DEFAULT else f"No plays from {source}."
    )
    ctx.out.emit({"source": source, "plays": rows}, text)
    return 0


COMMAND = register(
    CommandSpec(
        "history",
        "Show recent plays, or import those of Spotify",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title=lambda args: "Import plays" if args.action == IMPORT else "",
    )
)
