"""`tarab search WORDS`: songs, artists, albums and playlists by their words, also mistyped ones."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Collection, Sequence
from typing import Any

from ..core.playlist_covers import PlaylistCovers
from ..errors import EXIT_PARTIAL, UsageError
from ..language import expr
from ..query.text import track_table
from ..services.finding import Group, Keeps, SongHit, find_all, find_songs, in_playlist
from ..services.names import Named
from ..smart.context import EvalContext
from ..ui.plural import count
from .base import CommandSpec, Context, register

log = logging.getLogger("tarab")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `search`."""
    p.add_argument(
        "words", nargs="+", help='Words from title, artist, album, genre or lyrics ("..." for a phrase)'
    )
    p.add_argument(
        "-l",
        "--limit",
        type=int,
        default=20,
        help="Maximum number of results, with --group of each kind (default: 20)",
    )
    p.add_argument(
        "--group", action="store_true", help="Show artists, albums and playlists too, the best kind first"
    )
    p.add_argument("--in", dest="playlist", default="", metavar="PLAYLIST", help="Only songs of a playlist")
    p.add_argument(
        "-w", "--where", default="", metavar="FILTER", help="Only matching songs, e.g. 'genre:pop plays:0'"
    )


def check(args: argparse.Namespace) -> expr.Predicate:
    """The filter from `--where`. Raises `UsageError` for a mistake in it, or a limit of nothing."""
    if args.limit < 1:
        raise UsageError("--limit must be at least 1.")
    return expr.parse(args.where)


def _keeps(ctx: Context, found: EvalContext) -> Keeps | None:
    """What `--in` and `--where` leave (None: everything)."""
    where, args = check(ctx.args), ctx.args
    if not args.playlist:
        return (lambda song: where(song, found)) if args.where.strip() else None
    is_there = in_playlist(found, args.playlist)
    return lambda song: is_there(song) and where(song, found)


def _song_rows(hits: Sequence[SongHit], liked: Collection[str]) -> tuple[list[dict[str, Any]], str]:
    """Output into a pipe has only songs, so that `tarab add` can read it."""
    rows, _text = track_table([hit.song for hit in hits], liked)
    rows = [row | {"line": hit.line, "marks": hit.marks} for row, hit in zip(rows, hits, strict=True)]
    show_lines = sys.stdout.isatty()
    text = "\n".join(
        f"{row['index']:4d}. {row['label']}"
        + (f"\n        {row['line']}" if row["line"] and show_lines else "")
        for row in rows
    )
    return rows, text


def _name_rows(names: Sequence[Named], covers: PlaylistCovers | None) -> tuple[list[dict[str, Any]], str]:
    rows = [
        {
            "name": it.name,
            "artist": it.artist,
            "year": it.year,
            "tracks": it.tracks,
            "file": it.file,
        }
        | ({"cover": covers.told(it.name)} if covers else {})
        for it in names
    ]
    lines = [
        f"{i:4d}. {it.name}{f' by {it.artist}' if it.artist else ''}: {count(it.tracks, 'song')}"
        for i, it in enumerate(names, start=1)
    ]
    return rows, "\n".join(lines)


def _group(group: Group, ctx: EvalContext) -> tuple[dict[str, Any], str]:
    hits = [it for it in group.items if isinstance(it, SongHit)]
    names = [it for it in group.items if isinstance(it, Named)]
    covers = PlaylistCovers(ctx.store.cfg.state_dir) if group.kind == "playlists" else None
    rows, text = _song_rows(hits, ctx.liked) if hits else _name_rows(names, covers)
    title = "In the lyrics" if group.kind == "lyrics" else group.kind.capitalize()
    return {"kind": group.kind, "total": group.total, "items": rows}, f"{title} ({group.total})\n{text}"


def run(ctx: Context) -> int:
    """Execute `search`. Returns 1 when nothing matched."""
    found = ctx.app.context(ctx.steps())
    query, limit, keeps = " ".join(ctx.args.words), ctx.args.limit, _keeps(ctx, found)
    data: list[dict[str, Any]]
    if ctx.args.group:
        results = find_all(found, query, limit, keeps)
        groups = [_group(group, found) for group in results.found]
        data, text, corrected = (
            [row for row, _ in groups],
            "\n\n".join(t for _, t in groups),
            results.corrected,
        )
    else:
        songs = find_songs(found, query, limit, keeps)
        data, text = _song_rows(songs.found.hits, found.liked)
        corrected = songs.corrected
        ctx.out.meta["total"] = songs.found.tagged + songs.found.sung
    found.save()
    if not data:
        log.warning('No results for "%s".', query)
        return EXIT_PARTIAL
    if corrected:
        log.info('No results for "%s". Showing "%s".', query, corrected)
        ctx.out.meta["corrected"] = corrected
    ctx.out.emit(data, text)
    return 0


COMMAND = register(
    CommandSpec(
        "search",
        "Search the library by title, artist, album, genre or lyrics, also with typing mistakes",
        configure,
        run,
        mutates=False,
        check=lambda args, interactive: check(args),
    )
)
