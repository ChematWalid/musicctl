"""Stages that begin a pipeline: tracks of the library, of playlists, of the history or of a service."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence

from ..core.config import MusicConfig
from ..core.merged import merged_files
from ..core.positions import at_least_one
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..history import HISTORY
from ..history.stats import files_of_labels
from ..language import expr
from ..ops.pull import remote_tracks
from ..registry import nearest
from ..remotes import REMOTES
from ..services.collections import album_songs, albums, artist_songs
from ..services.finding import find_songs, in_playlist
from ..services.home import Home, songs_of
from ..services.place import Source as PlayedFrom
from ..services.recommend import Recommendation, fetch_recommendations
from ..services.seed_spec import SeedSpec
from ..services.seeds import resolve_seeds
from ..smart.context import Candidate, default_history
from ..smart.engine import candidates
from ..smart.rules import SmartRule
from ..ui.picker import pick_tracks
from .base import Run, clauses, stage
from .text import find_tracks


def library(run: Run, *playlists: str) -> list[Candidate]:
    """Tracks of `playlists` (each once), or the whole library."""
    for name in playlists:
        run.store.load_required(run.store.resolve(name))
    return candidates(SmartRule("", source=playlists), run.ctx)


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
    """What to base recommendations on (shared with `tarab recommend`)."""
    p.add_argument(
        "-s", "--size", type=at_least_one, default=15, help="Number of recommendations (default: 15)"
    )
    p.add_argument(
        "--from", dest="from_playlists", nargs="+", default=[], metavar="PL", help="Seed from playlists"
    )
    p.add_argument("--from-history", action="store_true", help="Seed from most-played songs in your history")
    p.add_argument(
        "--seed", nargs="+", default=[], metavar="SONG", help="Explicit seed songs ('Artist - Title')"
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
    cfg: MusicConfig, store: PlaylistStore, args: argparse.Namespace, skip: Sequence[str] = ()
) -> tuple[list[dict[str, str]], list[Recommendation]]:
    """`(seeds, recommendations)` for parsed `add_seed_options`, without the songs in `skip`."""
    spec = SeedSpec(args.from_playlists, args.seed, args.from_history, args.artist, args.genre, args.tag)
    seeds = resolve_seeds(store, spec, default_history(cfg))
    return seeds, fetch_recommendations(cfg, seeds, args.size, args.include_known, skip)


def playlist_names(nargs: str) -> Callable[[argparse.ArgumentParser], None]:
    """Declares `nargs` playlist names as arguments."""

    def configure(p: argparse.ArgumentParser) -> None:
        p.add_argument("playlists", nargs=nargs, metavar="PLAYLIST")

    return configure


def _list_options(p: argparse.ArgumentParser) -> None:
    playlist_names("*")(p)
    p.add_argument("--repeats", action="store_true", help="Keep songs that a playlist has several times")


@stage("list", "source", "Songs of playlists (without names: the whole library)", _list_options)
def _list(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    found = library(run, *args.playlists)
    if not (args.repeats and args.playlists):
        return found
    by_name = {t.filename: t for t in found}
    entries = [e for name in args.playlists for e in run.store.load(run.store.resolve(name))]
    return [by_name[e.filename] for e in entries if e.filename in by_name]


def _from_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("playlists", nargs="+", metavar="PLAYLIST|library")


@stage("from", "source", "Songs of playlists, or `from library`", _from_options, takes_clauses=True)
def _from(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    """A mistyped clause, as in `from library limt 3`, looks like a playlist."""
    if args.playlists == ["library"] and "library" not in args.quoted:
        return library(run)
    for name in args.playlists:
        hint = "" if run.store.exists(run.store.resolve(name)) else nearest(name, clauses())
        if hint:
            raise UsageError(f"There is no playlist {name!r}{hint}")
    return library(run, *args.playlists)


@stage("library", "source", "Every song in the library", takes_clauses=True)
def _library(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return library(run)


def _file_names(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "files", nargs="+", metavar="FILE", help="Its name in Tracks/, such as the `file` of `list`"
    )


@stage("files", "source", "These songs of the library, in this order", _file_names)
def _files(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    """A song that is named twice is there twice. One that was merged meanwhile is the one that stayed."""
    by_name = {track.filename: track for track in library(run)}
    merged = merged_files(run.cfg)
    names = [merged.get(file, file) for file in args.files]
    if missing := [name for name in names if name not in by_name]:
        raise UsageError(f"The library does not have {', '.join(missing)}.")
    return [by_name[name] for name in names]


def _section_name(p: argparse.ArgumentParser) -> None:
    p.add_argument("section", metavar="SECTION", help="Its id in `tarab home --json`, such as on_repeat")


@stage("home", "source", "Songs of a section of `tarab home`", _section_name)
def _home(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    title, songs = songs_of(Home(run.app, run.progress), args.section)
    run.source = PlayedFrom("query", title)
    return songs


def _name_words(p: argparse.ArgumentParser) -> None:
    p.add_argument("name", nargs="+", metavar="NAME")


@stage("artist", "source", "Songs of an artist, album by album", _name_words)
def _artist(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return artist_songs(library(run), " ".join(args.name))


def _album_options(p: argparse.ArgumentParser) -> None:
    _name_words(p)
    p.add_argument("--artist", default="", help="The artist of the album, where several have its name")


@stage("album", "source", "Songs of an album, in its order", _album_options)
def _album(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    """The album is named as it is: what the user typed may name neither it nor the artist."""
    songs = album_songs(library(run), " ".join(args.name), args.artist)
    [album] = albums(songs)
    run.source = PlayedFrom("album", album.name, album.artist)
    return songs


def _limit_option(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "-l", "--limit", type=at_least_one, default=20, help="Maximum number of songs (default: 20)"
    )


def _search_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("words", nargs="+", help="Words from the title, artist, album, genre or lyrics")
    p.add_argument("--in", dest="playlist", default="", metavar="PLAYLIST", help="Only songs of a playlist")
    _limit_option(p)


@stage("search", "source", "Library songs matching words in tags or lyrics", _search_options)
def _search(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    keeps = in_playlist(run.ctx, args.playlist) if args.playlist else None
    return [hit.song for hit in find_songs(run.ctx, " ".join(args.words), args.limit, keeps).found.hits]


@stage("history", "source", "Recently played songs, newest first", _limit_option, takes_clauses=True)
def _history(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    """The play knows its file, whose name may be another one than its tags."""
    plays = HISTORY.get(default_history(run.cfg)).plays(run.cfg)
    labels = list(dict.fromkeys(p.label for p in reversed(plays)))[: args.limit]
    files = files_of_labels(labels, plays, run.cfg.tracks_dir, merged_files(run.cfg))
    rows = [{"label": label, "file": file or ""} for label, file in zip(labels, files, strict=True)]
    return find_tracks(run.store, rows)


@stage("recommend", "source", "Songs you do not have yet, from YouTube Music", add_seed_options)
def _recommend(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    _seeds, recs = recommend(run.cfg, run.store, args)
    return [r.wanted() for r in recs]


def _remote_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("service", choices=REMOTES.names(), metavar="SERVICE", help=", ".join(REMOTES.names()))
    p.add_argument("playlist")


@stage("remote", "source", "Songs of a playlist as it is now on a service", _remote_options)
def _remote(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return remote_tracks(run.store, args.service, args.playlist)


@stage("browse", "either", "Pick songs with fzf (from the input, or the whole library)", interactive=True)
def _browse(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return pick(tracks if args.piped else library(run), run)
