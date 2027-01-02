"""Stages that do something with the tracks, and pass them on so that they can be chained."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from ..core.adding import position_for_new
from ..core.downloading import may_download
from ..core.fsutil import atomic_write_text
from ..core.positions import position
from ..errors import EXIT_PARTIAL
from ..formats import FORMATS, format_for_path
from ..formats.base import TrackRef
from ..ops.playlists import Wanted
from ..ops.tracks import absolute_entries, counted, localize, remove_files, still_there
from ..ops.transform import insert_entries
from ..services.player import PLAYERS, choose_player
from ..smart.context import Candidate
from ..tagging.fill import TAGGERS, TagReport, TagRun, fill
from ..tagging.genres import GenreReport, genres_per_song, tag_genres
from ..ui.plural import count
from ..ui.progress import ProgressTracker
from . import playing
from .base import Run, stage
from .sources import playlist_names

log = logging.getLogger("tarab")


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
        type=position,
        metavar="POS",
        help="'start', 'end' or a 1-based index (default: as the setting library.add_to says)",
    )
    p.add_argument("--force", action="store_true", help="Add songs that are already in the playlist")
    p.add_argument("--no-pin", action="store_true", help="Do not protect the songs from the next sync")


def targets(names: list[str], *fillers: str) -> list[str]:
    """Playlist names without a leading filler word (`add into Liked`)."""
    return names[1:] if len(names) > 1 and names[0].lower() in fillers else names


@stage("add", "action", "Add to playlists, downloading what is missing", _add_options)
def _add(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if not tracks:
        return _nothing("add", tracks, run)
    tracker = ProgressTracker(total=len(tracks), enabled=run.show_progress and not run.dry_run)
    names = [run.store.resolve(name) for name in targets(args.playlists, "into", "to")]
    place, wanted = position_for_new(run.cfg, args.at), Wanted(run.store, names)
    policy: Literal["allow", "skip"] = "allow" if args.force else "skip"
    with may_download(run.cfg.state_dir, run.lock_timeout):
        entries, refused = localize(run.store, tracks, run.dry_run, tracker, run.writing, playlist=names[0])
        missing = counted(refused)
        with run.writing():
            wanted.look()
            entries = entries if run.dry_run else still_there(run.store, entries)
            for name in names:
                result = insert_entries(
                    run.store, name, entries, place, policy, pin=not args.no_pin, dry_run=run.dry_run
                )
                message = f"{name}: added {result['added']}, skipped {result['skipped']}"
                run.report(
                    "add", message, playlist=name, failed=missing["failed"], left=missing["left"], **result
                )
    if refused:
        run.exit_code = EXIT_PARTIAL
    return tracks if run.dry_run else [t for t in tracks if t.filename]


@stage("remove", "action", "Remove from playlists", playlist_names("+"))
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


@stage("tag", "action", "Fill tags of the library songs: genres, clean, cover or gain", _tag_options)
def _tag(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    files = [run.cfg.tracks_dir / name for name in dict.fromkeys(t.filename for t in tracks) if name]
    if not files:
        return _nothing("tag", tracks, run)
    report: GenreReport | TagReport
    if args.what == "genres":
        limit = genres_per_song(run.cfg)
        report = tag_genres(
            run.cfg,
            max_genres=limit,
            dry_run=run.dry_run,
            files=files,
            progress=run.progress,
            changing=run.writing,
        )
    else:
        tagging = TagRun(run.cfg, files, dry_run=run.dry_run, progress=run.progress, changing=run.writing)
        report = fill(args.what, tagging)
    if report.failed:
        run.exit_code = EXIT_PARTIAL
    verb = "would tag" if run.dry_run else "tagged"
    message = f"tag {args.what}: {verb} {report.tagged} of {report.files_considered}, failed {report.failed}"
    run.report("tag", message, what=args.what, **asdict(report))
    return tracks


def _play_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--player", default="", choices=PLAYERS, metavar="PLAYER", help=", ".join(PLAYERS))
    playing.add_options(p)


@stage("play", "action", "Play the library songs, or add them to what plays", _play_options, interactive=True)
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


@stage("export", "action", "Write the library songs to a playlist file", _export_options)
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
    log.warning("No songs to %s.", action)
    run.exit_code = EXIT_PARTIAL
    return tracks
