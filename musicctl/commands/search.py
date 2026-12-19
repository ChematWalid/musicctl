"""`musicctl search WORDS`: full-text search over tags and lyrics."""

from __future__ import annotations

import argparse
import logging
import sys

from ..errors import EXIT_PARTIAL
from ..search import SearchIndex
from ..smart.engine import EvalContext
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `search`."""
    p.add_argument(
        "words", nargs="+", help='Words from title, artist, album, genre or lyrics ("..." for a phrase)'
    )
    p.add_argument("-l", "--limit", type=int, default=20, help="Maximum number of results (default: 20)")


def run(ctx: Context) -> int:
    """Execute `search`. Returns 1 when nothing matched."""
    bar = ctx.steps()
    ectx = EvalContext(ctx.cfg, ctx.store, progress=bar)
    index = SearchIndex(ctx.cfg.state_dir)
    index.update(ctx.cfg.tracks_dir, ectx.tags, bar)
    ectx.save()
    hits = index.search(" ".join(ctx.args.words), ctx.args.limit)
    if not hits:
        log.warning("Nothing found.")
        return EXIT_PARTIAL
    rows = [{"label": h.filename.rsplit(".", 1)[0], "file": h.filename, "line": h.line} for h in hits]
    show_lines = sys.stdout.isatty()  # piped output holds only tracks, so `musicctl add` can read it
    text = "\n".join(
        f"{i:4d}. {r['label']}" + (f"\n        {r['line']}" if r["line"] and show_lines else "")
        for i, r in enumerate(rows, start=1)
    )
    ctx.out.emit(rows, text)
    return 0


COMMAND = register(
    CommandSpec(
        "search", "Search the library by title, artist, album, genre or lyrics", configure, run, mutates=False
    )
)
