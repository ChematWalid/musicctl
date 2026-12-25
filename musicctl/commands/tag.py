"""`musicctl tag`: genres, clean names, missing album/year, cover art, ReplayGain, and the tags of one song."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict

from ..errors import EXIT_PARTIAL, UsageError
from ..tagging import GENRE_PROVIDERS
from ..tagging.edit import FIELDS, checked, edit
from ..tagging.fill import TAGGERS, TagRun, fill, library_files
from ..tagging.genres import genres_per_song, tag_genres
from ..ui.plural import count
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")

EDIT = "edit"
"""The action for one song; the others go through the whole library."""


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `tag`."""
    p.add_argument(
        "what",
        choices=["genres", *TAGGERS, EDIT],
        help="genres; clean: strip '(Official Video)'..., fill album and year; "
        "cover: embed missing art; gain: ReplayGain; edit: what you say about one song",
    )
    p.add_argument("file", nargs="?", default="", metavar="FILE", help="edit: filename in Tracks/")
    for name in FIELDS:
        text = f"edit: its {name} ('' removes it; several: give it several times)"
        p.add_argument(f"--{name}", action="append", metavar=name.upper(), help=text)
    p.add_argument(
        "--source",
        nargs="+",
        choices=GENRE_PROVIDERS.names(),
        default=[],
        help="genres: providers in order (default: musicbrainz, then the other configured ones)",
    )
    p.add_argument("--overwrite", action="store_true", help="genres, gain: replace existing tags too")
    p.add_argument("--max", type=int, default=0, help="genres: per file (default: [tagging] max_genres or 2)")


def _values(args: argparse.Namespace) -> dict[str, list[str]]:
    """What the options say about the song."""
    return {name: given for name in FIELDS if (given := getattr(args, name)) is not None}


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for options that do not go with what is to be done."""
    what, values = args.what, _values(args)
    if (what != "genres" and (args.source or args.max)) or (
        args.overwrite and what not in ("genres", "gain")
    ):
        raise UsageError(f"'tag {what}' does not take that option.")
    if what != EDIT and (args.file or values):
        raise UsageError(f"'tag {what}' is about all songs; 'tag edit FILE' changes one.")
    if what == EDIT and not (args.file and values):
        raise UsageError("'tag edit' needs a file and what to change, such as --title or --year.")
    checked(values)


def _edit(ctx: Context) -> int:
    file, values = ctx.args.file, _values(ctx.args)
    with ctx.changing():
        before = edit(ctx.cfg, file, values, ctx.dry_run)
    now = {name: texts for name, texts in checked(values).items() if name in before}
    lines = [f"  {name}: {_text(before[name])} -> {_text(now[name])}" for name in now]
    head = f"{file}: {'would change' if ctx.dry_run else 'changed'}" if now else f"{file}: nothing to change"
    ctx.out.emit({"file": file, "before": before, "after": now}, "\n".join([head, *lines]))
    return 0


def _text(values: list[str]) -> str:
    return "; ".join(values) or "(nothing)"


def run(ctx: Context) -> int:
    """Execute `tag`."""
    what, args = ctx.args.what, ctx.args
    check(args)
    if what == EDIT:
        return _edit(ctx)
    files = library_files(ctx.cfg)
    if not files:
        log.info("There is no music yet.", extra={"action": "add_songs"})
    if what != "genres":
        bar = ctx.steps()
        result = fill(what, TagRun(ctx.cfg, files, args.overwrite, ctx.dry_run, bar, ctx.changing))
        bar.finish("Tags done")
        ctx.out.emit(asdict(result), result.summary(ctx.dry_run))
        return EXIT_PARTIAL if result.failed else 0
    max_genres = args.max or genres_per_song(ctx.cfg)
    bar = ctx.steps()
    report = tag_genres(
        ctx.cfg, args.source, args.overwrite, max_genres, ctx.dry_run, files, bar, ctx.changing
    )
    bar.finish("Genres done")
    verb = "would tag" if ctx.dry_run else "tagged"
    lines = [
        f"{count(report.files_considered, 'file')}: {verb} {report.tagged}, already tagged {report.already_tagged}, "
        f"no genre found {report.no_genre_found}, failed {report.failed} ({count(report.lookups, 'artist lookup')})",
        *(f"  {e}" for e in report.examples),
    ]
    ctx.out.emit(asdict(report), "\n".join(lines))
    return EXIT_PARTIAL if report.failed else 0


TITLES = {
    "genres": "Fill in genres",
    "clean": "Clean up tags",
    "cover": "Embed missing covers",
    "gain": "Measure the loudness",
    EDIT: "Edit the tags of a song",
}
"""What the activity log calls the actions."""


COMMAND = register(
    CommandSpec(
        "tag",
        "Fill audio tags: genres, clean names, album/year, covers, ReplayGain",
        configure,
        run,
        locks_itself=True,
        title=lambda args: TITLES[args.what],
        kind=lambda args: "change" if args.what == EDIT else "task",
        check=check,
    )
)
