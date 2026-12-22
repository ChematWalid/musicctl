"""`musicctl tag`: genres, clean names, missing album/year, cover art and ReplayGain."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..errors import EXIT_PARTIAL, UsageError
from ..tagging import GENRE_PROVIDERS
from ..tagging.fill import TAGGERS, TagRun, fill, library_files
from ..tagging.genres import tag_genres
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `tag`."""
    p.add_argument(
        "what",
        choices=["genres", *TAGGERS],
        help="genres; clean: strip '(Official Video)'..., fill album and year; "
        "cover: embed missing art; gain: ReplayGain",
    )
    p.add_argument(
        "--source",
        nargs="+",
        choices=GENRE_PROVIDERS.names(),
        default=[],
        help="genres: providers in order (default: musicbrainz, then the other configured ones)",
    )
    p.add_argument("--overwrite", action="store_true", help="genres, gain: replace existing tags too")
    p.add_argument("--max", type=int, default=0, help="genres: per file (default: [tagging] max_genres or 2)")


def run(ctx: Context) -> int:
    """Execute `tag`."""
    what, args = ctx.args.what, ctx.args
    if what != "genres":
        if args.source or args.max or (args.overwrite and what != "gain"):
            raise UsageError(f"'tag {what}' does not take that option; see 'musicctl tag --help'")
        bar = ctx.steps()
        files = library_files(ctx.cfg)
        result = fill(what, TagRun(ctx.cfg, files, args.overwrite, ctx.dry_run, progress=bar))
        bar.finish("Tags done")
        ctx.out.emit(asdict(result), result.summary(ctx.dry_run))
        return EXIT_PARTIAL if result.failed else 0
    max_genres = args.max or int(ctx.cfg.section("tagging").get("max_genres", 2))
    bar = ctx.steps()
    report = tag_genres(ctx.cfg, args.source, args.overwrite, max_genres, ctx.dry_run, progress=bar)
    bar.finish("Genres done")
    verb = "would tag" if ctx.dry_run else "tagged"
    lines = [
        f"{report.files_considered} files: {verb} {report.tagged}, already tagged {report.already_tagged}, "
        f"no genre found {report.no_genre_found}, failed {report.failed} ({report.lookups} artist lookups)",
        *(f"  {e}" for e in report.examples),
    ]
    ctx.out.emit(asdict(report), "\n".join(lines))
    return EXIT_PARTIAL if report.failed else 0


TITLES = {
    "genres": "Fill in genres",
    "clean": "Clean up tags",
    "cover": "Embed missing covers",
    "gain": "Measure the loudness",
}
"""What the activity log calls the actions."""


COMMAND = register(
    CommandSpec(
        "tag",
        "Fill audio tags: genres, clean names, album/year, covers, ReplayGain",
        configure,
        run,
        title=lambda args: TITLES[args.what],
        kind="task",
    )
)
