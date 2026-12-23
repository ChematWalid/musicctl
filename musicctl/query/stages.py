"""
The built-in pipeline stages.

A stage turns the tracks of the previous stage into new tracks; actions pass their input on,
so they can be chained. `base.py` describes how to add one.
"""

from __future__ import annotations

import argparse
import logging
import random
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.positions import resolve_insert_index
from ..core.store import PlaylistStore
from ..errors import EXIT_PARTIAL, UsageError
from ..formats import FORMATS, format_for_path
from ..formats.base import TrackRef
from ..history import HISTORY
from ..ops.audio_duplicates import DuplicateReport, MergeResult, find_duplicates, merge_duplicates
from ..ops.pull import remote_tracks
from ..ops.tracks import absolute_entries, localize, remove_files
from ..ops.transform import insert_entries
from ..registry import nearest
from ..remotes import REMOTES
from ..services.player import PLAYERS, choose_player
from ..services.recommend import Recommendation, SeedSpec, fetch_recommendations, resolve_seeds
from ..smart.engine import Candidate, candidates, default_history
from ..smart.rules import SmartRule
from ..smart.sorting import DESCENDING_BY_DEFAULT, NEEDS_PLAYS, SORTERS, sort_tracks
from ..tagging.fill import TAGGERS, TagReport, TagRun, fill
from ..tagging.genres import GenreReport, tag_genres
from ..ui.picker import pick_tracks
from ..ui.plural import count
from ..ui.progress import ProgressTracker
from . import expr, playing
from .base import STAGES as STAGES
from .base import RaisingParser as RaisingParser
from .base import Run as Run
from .base import Stage as Stage
from .base import clauses
from .base import stage as stage
from .evaluator import execute as execute
from .text import find_tracks

log = logging.getLogger("musicctl")


def library(run: Run, *playlists: str) -> list[Candidate]:
    """Tracks of `playlists` (each once), or the whole library."""
    for name in playlists:
        run.store.load_required(run.store.resolve(name))
    return candidates(SmartRule("", source=playlists), run.ctx, with_tags=True)


def pick(tracks: list[Candidate], run: Run) -> list[Candidate]:
    """Let the user choose tracks in fzf, with the caches its preview reads filled first."""
    _ = run.ctx.lyrics
    run.ctx.save()
    return pick_tracks(tracks, run.cfg.path)


def matching(tracks: list[Candidate], where: str, run: Run) -> list[Candidate]:
    """The `tracks` that pass the filter expression `where`."""
    matches = expr.parse(where)
    return [t for t in tracks if matches(t, run.ctx)]


def add_seed_options(p: argparse.ArgumentParser) -> None:
    """What to base recommendations on (shared with `musicctl recommend`)."""
    p.add_argument("-s", "--size", type=int, default=15, help="Number of recommendations (default: 15)")
    p.add_argument(
        "--from", dest="from_playlists", nargs="+", default=[], metavar="PL", help="Seed from playlists"
    )
    p.add_argument("--from-history", action="store_true", help="Seed from most-played songs in your history")
    p.add_argument(
        "--seed", nargs="+", default=[], metavar="SONG", help="Explicit seed tracks ('Artist - Title')"
    )
    p.add_argument(
        "--artist", nargs="+", default=[], metavar="ARTIST", help="Songs by the artists and similar ones"
    )
    p.add_argument("--genre", nargs="+", default=[], metavar="GENRE", help="Songs of the genres")
    p.add_argument(
        "--tag", nargs="+", default=[], metavar="TAG", help="Songs for a mood or theme, e.g. 'late night'"
    )
    p.add_argument("--include-known", action="store_true", help="Include songs already in Tracks/")


def recommend(
    cfg: MusicConfig, store: PlaylistStore, args: argparse.Namespace
) -> tuple[list[dict[str, str]], list[Recommendation]]:
    """`(seeds, recommendations)` for parsed `add_seed_options`."""
    spec = SeedSpec(args.from_playlists, args.seed, args.from_history, args.artist, args.genre, args.tag)
    seeds = resolve_seeds(store, spec, default_history(cfg))
    return seeds, fetch_recommendations(cfg, seeds, size=args.size, include_known=args.include_known)


def _playlists(nargs: str) -> Callable[[argparse.ArgumentParser], None]:
    def configure(p: argparse.ArgumentParser) -> None:
        p.add_argument("playlists", nargs=nargs, metavar="PLAYLIST")

    return configure


def _list_options(p: argparse.ArgumentParser) -> None:
    _playlists("*")(p)
    p.add_argument("--repeats", action="store_true", help="Keep songs that a playlist has several times")


@stage("list", "source", "Tracks of playlists (without names: the whole library)", _list_options)
def _list(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    found = library(run, *args.playlists)
    if not (args.repeats and args.playlists):
        return found
    by_name = {t.filename: t for t in found}
    entries = [e for name in args.playlists for e in run.store.load(run.store.resolve(name))]
    return [by_name[e.filename] for e in entries if e.filename in by_name]


def _from_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("playlists", nargs="+", metavar="PLAYLIST|library")


@stage("from", "source", "Tracks of playlists, or `from library`", _from_options, takes_clauses=True)
def _from(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if args.playlists == ["library"] and "library" not in args.quoted:
        return library(run)
    for name in args.playlists:  # `from library limt 3`: a mistyped clause looks like a playlist
        hint = "" if run.store.exists(run.store.resolve(name)) else nearest(name, clauses())
        if hint:
            raise UsageError(f"There is no playlist {name!r}{hint}")
    return library(run, *args.playlists)


@stage("library", "source", "Every track in the library", takes_clauses=True)
def _library(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return library(run)


def _limit_option(p: argparse.ArgumentParser) -> None:
    p.add_argument("-l", "--limit", type=int, default=20, help="Maximum number of tracks (default: 20)")


def _search_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("words", nargs="+", help="Words from the title, artist, album, genre or lyrics")
    _limit_option(p)


@stage("search", "source", "Library tracks matching words in tags or lyrics", _search_options)
def _search(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    by_name = {c.filename: c for c in library(run)}
    hits = run.ctx.index.search(" ".join(args.words), args.limit)
    return [by_name[h.filename] for h in hits if h.filename in by_name]


@stage("history", "source", "Recently played tracks, newest first", _limit_option, takes_clauses=True)
def _history(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    plays = HISTORY.get(default_history(run.cfg)).plays(run.cfg)[::-1]
    labels = list(dict.fromkeys(p.label for p in plays))[: args.limit]
    return find_tracks(run.store, [{"label": label} for label in labels])


@stage("recommend", "source", "Songs you do not have yet, from YouTube Music", add_seed_options)
def _recommend(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    _seeds, recs = recommend(run.cfg, run.store, args)
    return [Candidate("", r.label, r.artist, r.title, 0, 0, url=r.url) for r in recs]


def _remote_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("service", choices=REMOTES.names(), metavar="SERVICE", help=", ".join(REMOTES.names()))
    p.add_argument("playlist")


@stage("remote", "source", "Tracks of a playlist as it is now on a service", _remote_options)
def _remote(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return remote_tracks(run.store, args.service, args.playlist)


@stage("browse", "either", "Pick tracks with fzf (from the input, or the whole library)", interactive=True)
def _browse(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return pick(tracks if args.piped else library(run), run)


@stage(
    "where",
    "filter",
    "Tracks matching a filter: genre:rap AND (plays>3 OR added<30)",
    None,
    takes_filter=True,
    clauses=("where",),
)
def _where(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return [t for t in tracks if args.filter(t, run.ctx)]


def _sort_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("key", choices=sorted(SORTERS))
    p.add_argument("direction", nargs="?", choices=["asc", "desc"])
    p.add_argument("--reverse", action="store_true")


@stage(
    "sort",
    "filter",
    "Sort (plays, last_played and added: highest first)",
    _sort_options,
    clauses=("order by", "sort by"),
)
def _sort(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if args.key in NEEDS_PLAYS:
        run.ctx.fill_plays(tracks)
    result = list(tracks)
    other_way = args.direction and (args.direction == "desc") != (args.key in DESCENDING_BY_DEFAULT)
    sort_tracks(result, args.key, args.reverse != bool(other_way))
    return result


def _count(p: argparse.ArgumentParser) -> None:
    p.add_argument("count", type=int, metavar="N")


@stage("limit", "filter", "The first N tracks", _count, clauses=("limit",))
def _limit(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return tracks[: max(args.count, 0)]


@stage("random", "filter", "N random tracks", _count)
def _random(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return random.sample(tracks, max(min(args.count, len(tracks)), 0))


def _valid(check: Callable[[str], object]) -> Callable[[str], str]:
    """An argument type that only runs `check`, which raises `ValueError` for bad text."""

    def convert(text: str) -> str:
        try:
            check(text)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from exc
        return text

    return convert


def _add_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("playlists", nargs="+", metavar="[into] PLAYLIST")
    p.add_argument(
        "--at",
        default="end",
        type=_valid(lambda text: resolve_insert_index(text, 0)),
        metavar="POS",
        help="'start', 'end' or a 1-based index",
    )
    p.add_argument("--force", action="store_true", help="Add tracks that are already in the playlist")
    p.add_argument("--no-pin", action="store_true", help="Do not protect the tracks from the next sync")


def duplicates_options(p: argparse.ArgumentParser) -> None:
    """Options of the `duplicates` stage and command."""
    p.add_argument(
        "--merge",
        action="store_true",
        help="Point playlists at the best file of each group and move the others to the trash folder",
    )


def duplicates(tracks: list[Candidate] | None, run: Run, merge: bool = False) -> DuplicateReport:
    """Find duplicate files among `tracks` (None: the library), merge them if asked, and report."""
    with run.writing() if merge else nullcontext():
        names = None if tracks is None else {t.filename for t in tracks}
        tags = {n: t for n, t in run.ctx.tags.items() if names is None or n in names}
        found = find_duplicates(run.cfg.tracks_dir, tags, run.progress)
        merging = merge and not run.dry_run
        result = merge_duplicates(run.store, found.groups) if merging else MergeResult()
    if result.playlists and run.refresh:
        run.app.refresh(result.playlists)
    if result.failed:
        run.exit_code = EXIT_PARTIAL
    lines = [f"keep {g.keep}\n" + "\n".join(f"     {name}" for name in g.others) for g in found.groups]
    lines += [f"not merged, they sound different: {' | '.join(pair)}" for pair in found.different_audio]
    files = sum(len(g.others) for g in found.groups)
    if merging and files:
        lines.append(
            f"Merged {len(result.merged)} of {count(files, 'file')}, updated {count(len(result.playlists), 'playlist')}; "
            f"the old files are in {result.trash}"
        )
    else:
        hint = " (merge them with --merge)" if files and not merge else ""
        lines.append(f"{count(files, 'duplicate file')} in {count(len(found.groups), 'group')}{hint}")
    if found.groups and not found.groups[0].confirmed:
        lines.append("Compared by name and length only: install fpcalc (Chromaprint) to compare the sound.")
    run.report("duplicates", "\n".join(lines), **asdict(found), **asdict(result))
    return found


@stage("duplicates", "either", "Tracks stored in several files, the best one first", duplicates_options)
def _duplicates(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    pool = tracks if args.piped else library(run)
    found = duplicates(pool, run, args.merge)
    by_name = {t.filename: t for t in pool}
    if not args.merge:  # only a selection, not an action
        run.reports.pop()
        run.messages.pop()
    elif not run.dry_run:
        return [by_name[g.keep] for g in found.groups]
    return [by_name[name] for g in found.groups for name in (g.keep, *g.others)]


def targets(names: list[str], *fillers: str) -> list[str]:
    """Playlist names without a leading filler word (`add into Liked`)."""
    return names[1:] if len(names) > 1 and names[0].lower() in fillers else names


@stage("add", "action", "Add to playlists, downloading what is missing", _add_options)
def _add(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if not tracks:
        return _nothing("add", tracks, run)
    with run.writing():
        tracker = ProgressTracker(total=len(tracks), enabled=run.show_progress and not run.dry_run)
        entries, failed = localize(run.store, tracks, run.dry_run, tracker)
        for name in targets(args.playlists, "into", "to"):
            policy: Literal["allow", "skip"] = "allow" if args.force else "skip"
            result = insert_entries(
                run.store, name, entries, args.at, policy, pin=not args.no_pin, dry_run=run.dry_run
            )
            message = f"{name}: added {result['added']}, skipped {result['skipped']}"
            run.report("add", message, playlist=name, failed=failed, **result)
    if failed:
        run.exit_code = EXIT_PARTIAL
    return tracks if run.dry_run else [t for t in tracks if t.filename]


@stage("remove", "action", "Remove from playlists", _playlists("+"))
def _remove(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if not tracks:
        return _nothing("remove", tracks, run)
    with run.writing():
        for name in targets(args.playlists, "from"):
            removed = remove_files(run.store, name, [t.filename for t in tracks], run.dry_run)
            run.report("remove", f"{name}: removed {len(removed)}", playlist=name, removed=removed)
    return tracks


def _tag_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("what", choices=["genres", *TAGGERS])


@stage("tag", "action", "Fill tags of the library tracks: genres, clean, cover or gain", _tag_options)
def _tag(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    files = [run.cfg.tracks_dir / name for name in dict.fromkeys(t.filename for t in tracks) if name]
    if not files:
        return _nothing("tag", tracks, run)
    report: GenreReport | TagReport
    with run.writing():
        if args.what == "genres":
            limit = int(run.cfg.section("tagging").get("max_genres", 2))
            report = tag_genres(
                run.cfg, max_genres=limit, dry_run=run.dry_run, files=files, progress=run.progress
            )
        else:
            report = fill(args.what, TagRun(run.cfg, files, dry_run=run.dry_run, progress=run.progress))
    if report.failed:
        run.exit_code = EXIT_PARTIAL
    verb = "would tag" if run.dry_run else "tagged"
    message = f"tag {args.what}: {verb} {report.tagged} of {report.files_considered}, failed {report.failed}"
    run.report("tag", message, what=args.what, **asdict(report))
    return tracks


def _play_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--player", default="", choices=PLAYERS, metavar="PLAYER", help=", ".join(PLAYERS))
    playing.add_options(p)


@stage(
    "play", "action", "Play the library tracks, or add them to what plays", _play_options, interactive=True
)
def _play(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    playing.check_options(args)
    entries = absolute_entries(run.store, tracks)
    if not entries:
        return _nothing("play", tracks, run)
    songs = count(len(entries), "song")
    if not run.dry_run and playing.queued(run.app, args, entries):
        run.report("play", f"Added to the queue: {songs}", queued=len(entries))
        return tracks
    place = playing.place_for(run.app, args, entries, run.source)
    player = choose_player(run.cfg, args.player)
    if not run.dry_run:
        playing.start(run.app, args, place)
    verb = "Playing" if args.background else "Played"
    run.report("play", f"{verb} {songs} in {player}", player=player, tracks=len(entries))
    return tracks


def _export_options(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "file",
        type=_valid(lambda text: format_for_path(Path(text))),
        help=f"Output file ({', '.join(FORMATS.names())})",
    )


@stage("export", "action", "Write the library tracks to a playlist file", _export_options)
def _export(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    target = Path(args.file).expanduser().resolve()
    refs = [TrackRef.from_label(e.label, e.path_str, e.duration) for e in absolute_entries(run.store, tracks)]
    if not refs:
        return _nothing("export", tracks, run)
    content = format_for_path(target).render(target.stem, refs)
    if not run.dry_run:
        atomic_write_text(target, content)
    run.report("export", f"{target}: {count(len(refs), 'song')}", file=str(target), tracks=len(refs))
    return tracks


def _nothing(action: str, tracks: list[Candidate], run: Run) -> list[Candidate]:
    log.warning("No tracks to %s.", action)
    run.exit_code = EXIT_PARTIAL
    return tracks
