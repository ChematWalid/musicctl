"""
Pipeline stages and their evaluator.

A stage turns the tracks of the previous stage into new tracks; actions pass their input on,
so they can be chained. To add one, write a function and decorate it with `@stage(...)`
(plugins: entry-point group `musicctl.stages`).
"""

from __future__ import annotations

import argparse
import logging
import random
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, NoReturn

from ..app import App
from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..errors import EXIT_PARTIAL, UsageError
from ..formats import FORMATS, format_for_path
from ..formats.base import TrackRef
from ..history import HISTORY
from ..ops.audio_duplicates import DuplicateReport, MergeResult, find_duplicates, merge_duplicates
from ..ops.pull import remote_tracks
from ..ops.tracks import absolute_entries, localize, remove_files
from ..ops.transform import insert_entries
from ..registry import Registry
from ..services.control import play_in_background
from ..services.player import choose_player, play
from ..services.recommend import Recommendation, SeedSpec, fetch_recommendations, resolve_seeds
from ..smart.engine import SORTERS, Candidate, candidates, default_history, sort_tracks
from ..smart.rules import SmartRule
from ..tagging.fill import TAGGERS, TagReport, TagRun, fill
from ..tagging.genres import GenreReport, tag_genres
from ..ui.picker import pick_tracks
from ..ui.progress import ProgressTracker
from . import expr
from .pipeline import Pipeline, parse_pipeline
from .text import find_tracks

log = logging.getLogger("musicctl")


@dataclass
class Run:
    """State of one pipeline run: services for stages, and what its actions reported."""

    app: App
    dry_run: bool = False
    refresh: bool = True
    lock_timeout: float = 10.0
    show_progress: bool = False
    progress: StepProgress = no_progress
    reports: list[dict[str, Any]] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    exit_code: int = 0

    def __post_init__(self) -> None:
        self.ctx = self.app.context(self.progress)

    @property
    def cfg(self) -> MusicConfig:
        """Loaded configuration."""
        return self.app.cfg

    @property
    def store(self) -> PlaylistStore:
        """Playlist store."""
        return self.app.store

    @contextmanager
    def writing(self) -> Iterator[None]:
        """Hold the library lock (not in dry runs)."""
        if self.dry_run:
            yield
            return
        with library_lock(self.cfg.state_dir, timeout=self.lock_timeout):
            yield

    def report(self, action: str, message: str, playlist: str = "", **data: Any) -> None:
        """Record an action's result; a changed `playlist` is refreshed in the players."""
        self.reports.append({"action": action, **({"playlist": playlist} if playlist else {}), **data})
        self.messages.append(message)
        if playlist and self.refresh:
            self.app.refresh([playlist], dry_run=self.dry_run)

    def close(self) -> None:
        """Persist caches."""
        self.ctx.save()


StageFn = Callable[[argparse.Namespace, list[Candidate], Run], list[Candidate]]


@dataclass(frozen=True)
class Stage:
    """A pipeline stage.

    Attributes:
        kind: `source` starts a pipeline, `filter` and `action` need input, `either` may do both.
        configure: Declares arguments (None: the stage takes its text unparsed, as `args.text`).
        interactive: Waits for the user, so `musicctl serve` refuses it without `--background`.
    """

    kind: Literal["source", "filter", "action", "either"]
    help: str
    configure: Callable[[argparse.ArgumentParser], None] | None
    run: StageFn
    interactive: bool = False


STAGES: Registry[Stage] = Registry("pipeline stage", "musicctl.stages")


class RaisingParser(argparse.ArgumentParser):
    """Raises `UsageError` instead of ending the process."""

    def error(self, message: str) -> NoReturn:
        """Report a bad argument."""
        raise UsageError(f"{self.prog}: {message} ({self.format_usage().strip()})")


def stage(
    name: str,
    kind: Literal["source", "filter", "action", "either"],
    help_text: str,
    configure: Callable[[argparse.ArgumentParser], None] | None = lambda p: None,
    interactive: bool = False,
) -> Callable[[StageFn], StageFn]:
    """Register the decorated function as stage `name`."""

    def decorator(fn: StageFn) -> StageFn:
        STAGES.register(name, Stage(kind, help_text, configure, fn, interactive))
        return fn

    return decorator


def _evaluate(pipeline: Pipeline, run: Run, tracks: list[Candidate] | None = None) -> list[Candidate]:
    for call in pipeline.calls:
        found = STAGES.get(call.name)
        if call.input is not None:
            if tracks is not None:
                raise UsageError(f"'{call.name}' gets input twice: from '|' and from '(...)'")
            tracks = _evaluate(call.input, run)
        if tracks is None and found.kind in ("filter", "action"):
            raise UsageError(f"'{call.name}' needs tracks: start with a source such as 'list Liked'")
        if tracks is not None and found.kind == "source":
            raise UsageError(f"'{call.name}' produces tracks: it can only start a pipeline")
        if found.configure is None:
            args = argparse.Namespace(text=" ".join(call.args))
        else:
            parser = RaisingParser(prog=call.name, description=found.help)
            found.configure(parser)
            args = parser.parse_args(call.args)
        args.piped = tracks is not None
        tracks = found.run(args, tracks or [], run)
    return tracks or []


def execute(text: str, run: Run) -> list[Candidate]:
    """
    Parse and run a pipeline, returning the tracks of its last stage.

    Raises:
        UsageError: On syntax errors, unknown stages or wrong arguments. Syntax and stage
            names are checked before anything runs.
    """
    pipeline = parse_pipeline(text, {n for n, s in STAGES.items() if s.configure is None})

    def check(p: Pipeline) -> None:
        for call in p.calls:
            waits = STAGES.get(call.name).interactive and "--background" not in call.args
            if waits and not run.app.interactive:
                raise UsageError(f"'{call.name}' needs a terminal; it is not available here")
            if call.name == "where":
                expr.parse(" ".join(call.args))
            if call.input is not None:
                check(call.input)

    check(pipeline)
    return _evaluate(pipeline, run)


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
    node = expr.parse(where)
    return [t for t in tracks if node.match(t, run.ctx)]


def add_seed_options(p: argparse.ArgumentParser) -> None:
    """What to base recommendations on (shared with `musicctl recommend`)."""
    p.add_argument("-s", "--size", type=int, default=15, help="Number of recommendations (default: 15)")
    p.add_argument(
        "--from", dest="from_playlists", nargs="+", default=[], metavar="PL", help="Seed from playlist(s)"
    )
    p.add_argument("--from-history", action="store_true", help="Seed from most-played songs in your history")
    p.add_argument(
        "--seed", nargs="+", default=[], metavar="SONG", help="Explicit seed track(s) ('Artist - Title')"
    )
    p.add_argument(
        "--artist", nargs="+", default=[], metavar="ARTIST", help="Songs by the artist(s) and similar ones"
    )
    p.add_argument("--genre", nargs="+", default=[], metavar="GENRE", help="Songs of the genre(s)")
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


@stage("list", "source", "Tracks of playlists (without names: the whole library)", _playlists("*"))
def _list(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return library(run, *args.playlists)


@stage("library", "source", "Every track in the library")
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


@stage("history", "source", "Recently played tracks, newest first", _limit_option)
def _history(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    plays = HISTORY.get(default_history(run.cfg)).plays(run.cfg)[::-1]
    labels = list(dict.fromkeys(p.label for p in plays))[: args.limit]
    return find_tracks(run.store, [{"label": label} for label in labels])


@stage("recommend", "source", "Songs you do not have yet, from YouTube Music", add_seed_options)
def _recommend(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    _seeds, recs = recommend(run.cfg, run.store, args)
    return [Candidate("", r.label, r.artist, r.title, 0, 0, url=r.url) for r in recs]


def _remote_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("service", help="ytmusic, subsonic or jellyfin")
    p.add_argument("playlist")


@stage("remote", "source", "Tracks of a playlist as it is now on a service", _remote_options)
def _remote(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return remote_tracks(run.store, args.service, args.playlist)


@stage("browse", "either", "Pick tracks with fzf (from the input, or the whole library)", interactive=True)
def _browse(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return pick(tracks if args.piped else library(run), run)


@stage("where", "filter", "Tracks matching a filter: genre:rap AND (plays>3 OR added<30)", None)
def _where(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return matching(tracks, args.text, run)


def _sort_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("key", choices=sorted(SORTERS))
    p.add_argument("--reverse", action="store_true")


@stage("sort", "filter", "Sort (plays, last_played and added: highest first)", _sort_options)
def _sort(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if args.key in ("plays", "last_played"):
        for t in tracks:
            played = run.ctx.plays_of(t)
            t.plays, t.last_played = (played.count, played.last_played) if played else (0, None)
    result = list(tracks)
    sort_tracks(result, args.key, args.reverse)
    return result


def _count(p: argparse.ArgumentParser) -> None:
    p.add_argument("count", type=int, metavar="N")


@stage("limit", "filter", "The first N tracks", _count)
def _limit(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return tracks[: max(args.count, 0)]


@stage("random", "filter", "N random tracks", _count)
def _random(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return random.sample(tracks, max(min(args.count, len(tracks)), 0))


def _add_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("playlists", nargs="+", metavar="[into] PLAYLIST")
    p.add_argument("--at", default="end", metavar="POS", help="'start', 'end' or a 1-based index")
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
    count = sum(len(g.others) for g in found.groups)
    if merging and count:
        lines.append(
            f"Merged {len(result.merged)} of {count} file(s), updated {len(result.playlists)} playlist(s); "
            f"the old files are in {result.trash}"
        )
    else:
        hint = " (merge them with --merge)" if count and not merge else ""
        lines.append(f"{count} duplicate file(s) in {len(found.groups)} group(s){hint}")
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


def _targets(names: list[str], *fillers: str) -> list[str]:
    """Playlist names without a leading filler word (`add into Liked`)."""
    return names[1:] if len(names) > 1 and names[0].lower() in fillers else names


@stage("add", "action", "Add to playlists, downloading what is missing", _add_options)
def _add(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if not tracks:
        return _nothing("add", tracks, run)
    with run.writing():
        tracker = ProgressTracker(total=len(tracks), enabled=run.show_progress and not run.dry_run)
        entries, failed = localize(run.store, tracks, run.dry_run, tracker)
        for name in _targets(args.playlists, "into", "to"):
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
        for name in _targets(args.playlists, "from"):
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
    p.add_argument("--player", default="", help="mpv, cliamp, vlc or audacious")
    p.add_argument("--background", action="store_true", help="Return at once, without a window")


@stage("play", "action", "Play the library tracks", _play_options, interactive=True)
def _play(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    entries = absolute_entries(run.store, tracks)
    if not entries:
        return _nothing("play", tracks, run)
    player = choose_player(run.cfg, args.player)
    if not run.dry_run:
        start = play_in_background if args.background else play
        start(run.cfg, player, run.store.codec.dumps(entries))
    verb = "Playing" if args.background else "Played"
    run.report("play", f"{verb} {len(entries)} track(s) in {player}", player=player, tracks=len(entries))
    return tracks


def _export_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("file", type=Path, help=f"Output file ({', '.join(FORMATS.names())})")


@stage("export", "action", "Write the library tracks to a playlist file", _export_options)
def _export(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    target = args.file.expanduser().resolve()
    refs = [TrackRef.from_label(e.label, e.path_str, e.duration) for e in absolute_entries(run.store, tracks)]
    if not refs:
        return _nothing("export", tracks, run)
    content = format_for_path(target).render(target.stem, refs)
    if not run.dry_run:
        atomic_write_text(target, content)
    run.report("export", f"{target}: {len(refs)} track(s)", file=str(target), tracks=len(refs))
    return tracks


def _nothing(action: str, tracks: list[Candidate], run: Run) -> list[Candidate]:
    log.warning("No tracks to %s.", action)
    run.exit_code = EXIT_PARTIAL
    return tracks
