"""`tarab undo`: restore playlists to their state before the last change, or an earlier one."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime

from ..core.snapshots import Snapshots
from ..errors import UsageError
from ..lyrics.by_hand import undo as undo_lyrics
from ..lyrics.told import lines_of
from ..ops.bring_batch import bring_batch
from ..ops.undo import Undone, undo_all
from ..ops.versions import go_back, versions
from ..tagging.edit import song_of, undo_edit
from ..themes import changes
from ..ui.plural import count
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `undo`."""
    p.add_argument(
        "playlists",
        nargs="*",
        metavar="PLAYLIST",
        help="Playlists to restore (default: the most recently changed); all, or none if one cannot be",
    )
    p.add_argument("--list", action="store_true", help="Show the earlier versions instead of restoring")
    p.add_argument("--to", metavar="VERSION", help="Go back to this version of PLAYLIST (see --list)")
    p.add_argument(
        "--batch", metavar="ID", help="Bring back the songs that went with a day (`activity` names the ID)"
    )
    p.add_argument("--tags", metavar="FILE", help="Take back the last `tag edit` of this song")
    p.add_argument(
        "--lyrics",
        metavar="FILE",
        help="Take back the last `lyrics edit`, `remove` or `transcribe` of this song",
    )
    p.add_argument("--theme", action="store_true", help="Take back the last change of the themes of the GUI")
    p.add_argument("--no-refresh", action="store_true", help="Skip refreshing players")


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for `--to` without a playlist, and for options that exclude each other."""
    alone = [f"--{name}" for name in ("batch", "tags", "lyrics") if getattr(args, name) is not None]
    alone += ["--theme"] * args.theme
    if len(alone) > 1 or (alone and (args.playlists or args.list or args.to is not None)):
        raise UsageError(f"{alone[0]} goes with neither a playlist nor another option.")
    if args.to is not None and (args.list or len(args.playlists) != 1):
        raise UsageError("--to goes with the name of one playlist, and not with --list.")
    if args.list and len(args.playlists) > 1:
        raise UsageError("--list goes with the name of one playlist.")


def _list(ctx: Context, snaps: Snapshots, name: str) -> int:
    found = versions(ctx.app, snaps, name)
    lines = [
        f"  {it.id}  until {datetime.fromisoformat(it.until):%a %d %b %Y %H:%M}: "
        f"{count(it.tracks, 'song')} (then: {it.change})"
        for it in found
    ]
    ctx.out.emit(
        {
            "playlist": name,
            "snapshots": [p.stem for p in snaps.list(name)],
            "versions": [asdict(it) for it in found],
        },
        "\n".join([f"{name}: {count(len(found), 'earlier version')}", *lines]),
    )
    return 0


def _songs_back(songs: Sequence[str]) -> str:
    return f" From the trash: {count(len(songs), 'song')}." if songs else ""


def _go_back(ctx: Context, snaps: Snapshots, name: str) -> int:
    tracks, songs = go_back(ctx.app, snaps, name, ctx.args.to, ctx.dry_run)
    ctx.refresh([name])
    message = f"'{name}' is what it was then ({count(tracks, 'song')}). Run undo to take that back."
    payload = {"playlist": name, "tracks": tracks, "removed": False, "songs_back": songs}
    ctx.out.emit(payload, message + _songs_back(songs))
    return 0


def _bring_batch(ctx: Context) -> int:
    done = bring_batch(ctx.app, ctx.args.batch, ctx.dry_run)
    ctx.refresh([done.playlist])
    message = f"'{done.playlist}' has {count(done.tracks, 'song')}."
    if done.taken:
        message += (
            f" Still in the trash, as the library has other files of that name: {', '.join(done.taken)}."
        )
    ctx.out.emit(asdict(done), message + _songs_back(done.songs_back))
    return 0


def _undo_tags(ctx: Context) -> int:
    file = ctx.args.tags
    values = undo_edit(ctx.cfg, file, ctx.dry_run)
    ctx.out.emit(
        {"file": file, "tags": values}, f"The tags of '{file}' are as before. Run undo again to redo."
    )
    return 0


def _undo_lyrics(ctx: Context) -> int:
    song = song_of(ctx.cfg, ctx.args.lyrics)
    undo_lyrics(ctx.cfg, song, ctx.dry_run)
    message = f"The lyrics of '{song.name}' are as before. Run undo again to redo."
    ctx.out.emit({"file": song.name, "lines": lines_of(song)}, message)
    return 0


def _undo_theme(ctx: Context) -> int:
    changes.undo(changes.Place(ctx.cfg, ctx.dry_run, ctx.args.lock_timeout))
    ctx.out.emit({}, "The themes are as before. Run undo again to redo.")
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" for `--list`)."""
    if args.batch is not None:
        return "Bring back the songs of a day"
    if args.tags is not None:
        return "Undo the edit of the tags of a song"
    if args.lyrics is not None:
        return "Undo the change of the lyrics of a song"
    if args.theme:
        return "Undo the last change of the themes"
    if args.to is not None:
        return f"Restore an earlier version of {', '.join(args.playlists)}"
    return "" if args.list else f"Undo the last change of {', '.join(args.playlists) or 'a playlist'}"


def run(ctx: Context) -> int:
    """Execute `undo`. A theme can be taken back while a sync has the library."""
    check(ctx.args)
    if ctx.args.theme:
        return _undo_theme(ctx)
    with ctx.changing():
        return _undo_playlists(ctx)


def _named(ctx: Context, snaps: Snapshots) -> list[str]:
    """The playlists that are meant, each once."""
    names = list(dict.fromkeys(map(ctx.store.resolve, ctx.args.playlists)))
    if not names and (latest := snaps.latest_changed()):
        names = [latest]
    if not names:
        raise UsageError("Nothing to undo yet.")
    return names


def _told(name: str, done: Undone) -> tuple[dict[str, object], str]:
    """`(data, message)` about what was done to `name`."""
    payload: dict[str, object] = {"playlist": done.playlist}
    if done.renamed_from:
        payload["from"] = done.renamed_from
        message = f"Renamed '{done.renamed_from}' back to '{done.playlist}'. Run undo again to redo."
    elif done.removed:
        message = f"Removed '{name}', which the last change had created. Run undo again to redo."
    else:
        message = f"Restored '{name}' ({count(done.tracks, 'song')}). Run undo again to redo."
    payload |= {"tracks": done.tracks, "removed": done.removed, "songs_back": list(done.songs)}
    return payload, message + _songs_back(done.songs)


def _undo_playlists(ctx: Context) -> int:
    """Undoing twice redoes (the undo itself is snapshotted)."""
    if ctx.args.batch is not None:
        return _bring_batch(ctx)
    if ctx.args.tags is not None:
        return _undo_tags(ctx)
    if ctx.args.lyrics is not None:
        return _undo_lyrics(ctx)
    snaps = Snapshots(ctx.cfg.state_dir)
    names = _named(ctx, snaps)
    if ctx.args.list:
        return _list(ctx, snaps, names[0])
    if ctx.args.to is not None:
        return _go_back(ctx, snaps, names[0])
    undone = undo_all(ctx.app, snaps, names, ctx.dry_run)
    ctx.refresh([done.playlist for done in undone if not done.removed])
    told = [_told(name, done) for name, done in zip(names, undone, strict=True)]
    data = [payload for payload, _message in told]
    ctx.out.emit({"undone": data} if len(data) > 1 else data[0], "\n".join(text for _data, text in told))
    return 0


COMMAND = register(
    CommandSpec(
        "undo",
        "Restore playlists to before their last change",
        configure,
        run,
        locks_itself=True,
        title=title,
        check=check,
    )
)
