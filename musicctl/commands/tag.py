"""`musicctl tag genres`: fill genre tags from MusicBrainz / Last.fm."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..errors import EXIT_PARTIAL
from ..tagging import GENRE_PROVIDERS
from ..tagging.genres import tag_genres
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `tag`."""
    p.add_argument("what", choices=["genres"], help="Which tag to fill")
    p.add_argument(
        "--source",
        nargs="+",
        choices=GENRE_PROVIDERS.names(),
        default=[],
        help="Providers in order (default: musicbrainz, then the other configured ones)",
    )
    p.add_argument("--overwrite", action="store_true", help="Replace existing genre tags too")
    p.add_argument("--max", type=int, default=0, help="Genres per file (default: [tagging] max_genres or 2)")


def run(ctx: Context) -> int:
    """Execute `tag genres`."""
    max_genres = ctx.args.max or int(ctx.cfg.section("tagging").get("max_genres", 2))
    bar = ctx.steps()
    report = tag_genres(ctx.cfg, ctx.args.source, ctx.args.overwrite, max_genres, ctx.dry_run, progress=bar)
    bar.finish("Genres done")
    verb = "would tag" if ctx.dry_run else "tagged"
    lines = [
        f"{report.files_considered} files: {verb} {report.tagged}, already tagged {report.already_tagged}, "
        f"no genre found {report.no_genre_found}, failed {report.failed} ({report.lookups} artist lookups)",
        *(f"  {e}" for e in report.examples),
    ]
    ctx.out.emit(asdict(report), "\n".join(lines))
    return EXIT_PARTIAL if report.failed else 0


COMMAND = register(CommandSpec("tag", "Fill audio tags (genres from MusicBrainz / Last.fm)", configure, run))
