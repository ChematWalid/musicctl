"""`musicctl library`: where the library is, and using, moving or filling it."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict
from typing import Any

from ..core.downloading import take_turn
from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL, UsageError
from ..ops.library import adding, emptying, folders, moving, plan
from ..ops.library.folders import FolderState
from ..ops.library.identity import remember
from ..ui.planned import planned
from ..ui.plural import count
from ..ui.prompt import confirm
from .base import CommandSpec, Context, register

SHOWN = 10
GIGABYTE = 1024**3
ALONE = ("show", "keep", "empty-trash")
"""The actions without a folder."""


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `library`."""
    p.add_argument(
        "action",
        nargs="?",
        choices=list(ACTIONS),
        default="show",
        help="show: both folders (default); use: another library or an empty folder; move: take songs and "
        "playlists to another folder; add: songs from any folder and those inside it; "
        "keep: go on with an empty folder that was taken for the place of a missing disk; "
        "empty-trash: delete for good what went out of the library with a day or as a duplicate",
    )
    p.add_argument("folder", nargs="?", metavar="FOLDER")
    how = p.add_mutually_exclusive_group()
    how.add_argument(
        "--copy", dest="how", action="store_const", const="copy", help="add: change nothing there (default)"
    )
    how.add_argument(
        "--move", dest="how", action="store_const", const="move", help="add: delete there what was copied"
    )
    how.add_argument(
        "--link", dest="how", action="store_const", const="link", help="add: leave the files where they are"
    )
    p.add_argument(
        "--give-up", action="store_true", help="move: forget a move that broke off; nothing is deleted"
    )


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for arguments that do not fit together."""
    if args.how and args.action != "add":
        raise UsageError("--copy, --move and --link go with `library add FOLDER`.")
    if args.give_up and (args.action != "move" or args.folder):
        raise UsageError("--give-up goes with `library move`, without a folder.")
    if args.action not in ALONE and not args.folder and not args.give_up:
        raise UsageError(f"`library {args.action}` needs a folder.")
    if args.action in ALONE and args.folder:
        raise UsageError(f"`library {args.action}` takes no folder.")


def _locked(ctx: Context) -> AbstractContextManager[object]:
    if ctx.dry_run:
        return nullcontext()
    return library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout)


def _elsewhere(ctx: Context) -> AbstractContextManager[object]:
    """For what changes where the library is: a running download would go on writing into the old folder."""
    if not ctx.dry_run:
        take_turn()
    return _locked(ctx)


def gigabytes(size: int) -> str:
    """`1.5 GB`."""
    return f"{size / GIGABYTE:.1f} GB"


def state(ctx: Context) -> dict[str, Any]:
    """
    Both folders, what is in the trash, and a move that has not ended.

    With `in_use`, only the old files are still to be deleted.
    """
    songs, playlists = folders.look(ctx.cfg)
    going = plan.load(ctx.cfg.state_dir)
    unfinished = None
    if going:
        unfinished = {
            "folder": str(going.tracks.parent),
            "in_use": ctx.cfg.tracks_dir == going.tracks,
        }
    return {
        "songs": asdict(songs),
        "playlists": asdict(playlists),
        "trash": asdict(emptying.look(ctx.cfg)),
        "unfinished_move": unfinished,
    }


def _lines(name: str, noun: str, it: FolderState) -> list[str]:
    if it.problem:
        return [f"{name} {it.problem}"]
    if not it.exists:
        return [f"{name} {it.path}", "           not there yet: it is made with the first song"]
    return [
        f"{name} {it.path}",
        f"           {count(it.items, noun)}, {gigabytes(it.size)}, {gigabytes(it.free)} free",
    ]


def _show(ctx: Context) -> int:
    songs, playlists = folders.look(ctx.cfg)
    data = state(ctx)
    lines = _lines("Songs:    ", "song", songs) + _lines("Playlists:", "playlist", playlists)
    if (trash := data["trash"])["size"]:
        lines.append(
            f"Trash:     {count(trash['songs'], 'song')}, {gigabytes(trash['size'])}, in {trash['folder']}"
        )
        lines.append("           `musicctl library empty-trash` deletes them for good")
    if going := data["unfinished_move"]:
        lines.append(
            f"A move to {going['folder']} has not ended: `musicctl library move {going['folder']}` goes on, "
            "`musicctl library move --give-up` leaves everything as it is now."
        )
    ctx.out.emit(data, "\n".join(lines))
    return 0


def _use(ctx: Context) -> int:
    with _elsewhere(ctx):
        cfg = folders.use(ctx.cfg, ctx.args.folder, dry_run=ctx.dry_run)
    songs, playlists = folders.look(cfg)
    ctx.out.emit(
        {"songs": asdict(songs), "playlists": asdict(playlists)},
        f"The library is in {cfg.tracks_dir.parent}: {count(songs.items, 'song')}, "
        f"{count(playlists.items, 'playlist')}.",
    )
    return 0


def _keep(ctx: Context) -> int:
    """Go on with the folders as they are."""
    if folders.begins_anew(ctx.cfg) and not (ctx.out.json_mode or ctx.dry_run):
        confirm(
            "The library begins empty in this folder, and the next sync downloads the songs again. "
            "Nothing is changed on the disk that is not connected."
        )
    folders.keep(ctx.cfg, ctx.dry_run)
    ctx.out.emit(state(ctx), f"The library stays in {ctx.cfg.tracks_dir}, as it is now.")
    return 0


def _empty_trash(ctx: Context) -> int:
    would = emptying.clear(ctx.cfg, dry_run=True)
    songs, size = count(len(would.songs), "song"), gigabytes(would.size)
    if ctx.dry_run:
        ctx.out.emit_plan(
            asdict(would), planned(f"delete {songs} from the trash, for good", would.songs, deletes=True)
        )
        return 0
    if would.size and not ctx.out.json_mode:
        confirm(f"Delete {songs} from the trash for good ({size}). `undo` can no longer bring them back.")
    with _locked(ctx):
        done = emptying.clear(ctx.cfg)
    ctx.out.emit(
        asdict(done),
        f"Deleted from the trash for good: {count(len(done.songs), 'song')}, {gigabytes(done.size)}.",
    )
    return EXIT_PARTIAL if done.failed else 0


def _give_up(ctx: Context) -> int:
    with _elsewhere(ctx):
        used, other = moving.give_up(ctx.cfg, ctx.dry_run)
    ctx.out.emit(
        {"in_use": str(used), "not_needed": str(other)},
        f"The library in use is {used}. Nothing was deleted: in {other} are files that you may delete.",
    )
    return 0


def _move(ctx: Context) -> int:
    if ctx.args.give_up:
        return _give_up(ctx)
    bar = ctx.steps()
    with _elsewhere(ctx):
        done = moving.move(ctx.cfg, ctx.args.folder, ctx.dry_run, bar)
    bar.finish("Library moved")
    verb = "Would move" if ctx.dry_run else "Moved"
    how = "on the same drive, without copying" if done.linked else "copied and compared"
    lines = [
        f"{verb} {count(done.songs, 'song')} ({gigabytes(done.size)}) and {count(done.lists, 'playlist')} "
        f"to {done.tracks} and {done.playlists}, {how}.",
        *done.notes,
    ]
    if done.left:
        lines.append(
            f"Not from musicctl, or changed meanwhile, so {'it stays' if ctx.dry_run else 'still there'}:"
        )
        lines += [f"  {path}" for path in done.left[:SHOWN]]
        lines += [f"  and {len(done.left) - SHOWN} more"] if len(done.left) > SHOWN else []
    ctx.out.emit(asdict(done), "\n".join(lines))
    return 0


def _add(ctx: Context) -> int:
    bar = ctx.steps()
    how: adding.How = ctx.args.how or "copy"
    with _locked(ctx):
        done = adding.add(ctx.cfg, ctx.args.folder, how, ctx.dry_run, bar)
    if not ctx.dry_run:
        remember(ctx.cfg)
    bar.finish("Songs added")
    verb = "would be added" if ctx.dry_run else "added"
    text = (
        f"{count(done.found, 'song')} found ({gigabytes(done.size)}): {done.added} {verb}, "
        f"{len(done.doubles)} in the library already, {len(done.failed)} failed"
    )
    ctx.out.emit(asdict(done), "\n".join([text, *(f"  {line}" for line in done.failed[:SHOWN])]))
    return EXIT_PARTIAL if done.failed else 0


ACTIONS: dict[str, Callable[[Context], int]] = {
    "show": _show,
    "use": _use,
    "move": _move,
    "add": _add,
    "keep": _keep,
    "empty-trash": _empty_trash,
}


def run(ctx: Context) -> int:
    """Execute `library`."""
    check(ctx.args)
    return ACTIONS[ctx.args.action](ctx)


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" when it only prints)."""
    if args.action == "keep":
        return "Go on with the folders of the library as they are"
    if args.action == "empty-trash":
        return "Empty the trash"
    if args.give_up:
        return "Change the library back to one place"
    titles = {"use": "Change the library to", "move": "Move the library to", "add": "Add the songs in"}
    return f"{titles[args.action]} {args.folder}" if args.action in titles else ""


COMMAND = register(
    CommandSpec(
        "library",
        "Show the folders of the library, use or move them, add songs from a folder",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title=title,
        kind="task",
        check=check,
    )
)
