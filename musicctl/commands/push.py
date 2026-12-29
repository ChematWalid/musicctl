"""`musicctl push ytmusic`: create/replace playlists on your YouTube Music account."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping

from ..errors import EXIT_PARTIAL, UsageError
from ..ops.push import describe_videos, push_changes
from ..services.song_videos import find_videos
from ..services.ytm_push import Pushed, push_playlist
from ..services.ytmusic import PRIVACY_CHOICES, PushState
from ..ui.plural import count
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")

SHOWN = 10
"""Songs that are named in the message; the results have all."""


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `push`."""
    p.add_argument("service", choices=["ytmusic"], help="Where to push")
    p.add_argument("playlists", nargs="*", metavar="NAME", help="Playlists to push")
    p.add_argument("--all", action="store_true", help="Push every playlist")
    p.add_argument(
        "--privacy",
        choices=PRIVACY_CHOICES,
        default=PRIVACY_CHOICES[0],
        help="Privacy of newly created playlists",
    )


def _preview(ctx: Context, names: list[str]) -> int:
    """The video of each song and what would change there. Searches, but changes nothing."""
    results, plan, lists = [], [], []
    for name in names:
        bar = ctx.steps()
        videos = find_videos(ctx.cfg, ctx.store.load_required(name), PushState(ctx.cfg.state_dir), bar)
        plan += push_changes(ctx.store, name, ctx.args.privacy, videos)
        bar.finish(f"{name} compared")
        lists.append(describe_videos(name, videos))
        results.append({"playlist": name, **Pushed(videos).payload(), "pushed": 0})
    ctx.out.emit_plan({"service": ctx.args.service, "results": results}, plan, "\n".join(lists))
    return 0


def _songs(songs: int, missing: int) -> str:
    return f"{songs - missing} of {count(songs, 'song')}" if missing else count(songs, "song")


def _describe(name: str, done: Pushed) -> str:
    corrected = f", {len(done.corrected)} corrected" if done.corrected else ""
    lines = [f"  {name}: {_songs(len(done.songs), len(done.missing))}{corrected}"]
    lines += [f"    left out: {song.label} ({song.problem})" for song in done.missing]
    return "\n".join(lines)


def _summary(pushed: Mapping[str, Pushed]) -> str:
    """The total in one line, then a line for each playlist."""
    songs = sum(len(done.songs) for done in pushed.values())
    missing = sum(len(done.missing) for done in pushed.values())
    total = f"Pushed to YouTube Music: {count(len(pushed), 'playlist')}, {_songs(songs, missing)}."
    return "\n".join([total, *(_describe(name, done) for name, done in pushed.items())])


def _left_out(pushed: Mapping[str, Pushed]) -> str:
    """Each song that has no video, with the playlists that it is missing from ("": there is none)."""
    places: dict[str, dict[str, None]] = {}
    for name, done in pushed.items():
        for song in done.missing:
            places.setdefault(song.label, {})[name] = None
    if not places:
        return ""
    lines = [f"{label} (in {', '.join(names)})" for label, names in places.items()]
    if len(lines) > SHOWN:
        lines[SHOWN:] = [f"and {len(lines) - SHOWN} more"]
    return "\n".join(
        [f"YouTube Music has no match for {count(len(places), 'song')}, so it was left out:", *lines]
    )


def run(ctx: Context) -> int:
    """Execute `push`. Returns 1 when some songs were left out."""
    names = ctx.store.names() if ctx.args.all else [ctx.store.resolve(n) for n in ctx.args.playlists]
    if not names:
        raise UsageError("Name the playlists to push, or pass --all.")
    for name in names:
        ctx.store.load_required(name)
    if ctx.dry_run:
        return _preview(ctx, names)
    pushed: dict[str, Pushed] = {}
    for name in names:
        bar = ctx.steps()
        entries = ctx.store.load_required(name)
        pushed[name] = push_playlist(ctx.cfg, name, entries, ctx.args.privacy, progress=bar)
        bar.finish(f"{name} pushed")
    ctx.out.emit(
        {
            "service": ctx.args.service,
            "results": [{"playlist": name, **done.payload()} for name, done in pushed.items()],
        },
        _summary(pushed),
    )
    ctx.out.only_missing = True
    if not (left_out := _left_out(pushed)):
        return 0
    log.warning("%s", left_out)
    return EXIT_PARTIAL


COMMAND = register(
    CommandSpec(
        "push",
        "Push playlists to YouTube Music (for Metrolist & co.)",
        configure,
        run,
        mutates=False,
        title=lambda args: f"Push {', '.join(args.playlists) or 'every playlist'} to {args.service}",
        kind="task",
    )
)
