"""`tarab playlist`: create, rename, delete, pin, sort or illustrate playlists, and move or drop tracks by position."""

from __future__ import annotations

import argparse
from dataclasses import asdict

from ..core.positions import position
from ..errors import UsageError
from ..ops import entries, playlist_covers, playlists
from ..ops.move_into import move_into
from ..platform.programs import command_line
from .args import add_no_refresh
from .base import CommandSpec, Context, register

USAGE = {
    "create": "create NAME",
    "rename": "rename OLD NEW",
    "delete": "delete NAME...",
    "move": "move NAME POSITION... --to POS | --into=PLAYLIST [--at POS]",
    "drop": "drop NAME POSITION...",
    "sort": "sort NAME KEY [--reverse]",
    "pin": "pin NAME...",
    "unpin": "unpin NAME...",
    "cover": "cover NAME... (--image FILE | --no-image)",
}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `playlist`."""
    p.formatter_class = argparse.RawDescriptionHelpFormatter
    p.epilog = "Actions:\n" + "\n".join(f"  tarab playlist {u}" for u in USAGE.values())
    p.add_argument("action", choices=list(USAGE))
    p.add_argument(
        "playlists",
        nargs="+",
        metavar="NAME",
        help="Playlist names; for move and drop, one name and the positions that `list NAME` shows; "
        "for sort, one name and a key of `list --sort`; pin keeps playlists at the top of the window's list",
    )
    p.add_argument(
        "--to", metavar="POS", help="move: new position of the first moved song: start, end, 5, -1 (last)"
    )
    p.add_argument(
        "--into",
        metavar="PLAYLIST",
        help="move: to this playlist; what it has already is not added",
    )
    p.add_argument(
        "--at",
        type=position,
        metavar="POS",
        help="move --into: start, end or a 1-based index there (default: as the setting library.add_to says)",
    )
    p.add_argument("--reverse", action="store_true", help="sort: the other way round")
    p.add_argument(
        "--image",
        metavar="FILE",
        help="cover: a JPEG, PNG or WebP that stands for the playlists; a copy is kept",
    )
    p.add_argument("--no-image", action="store_true", help="cover: show the covers of the songs again")
    add_no_refresh(p)


def _positions(raw: list[str]) -> list[int]:
    try:
        return [int(p) for p in raw]
    except ValueError as exc:
        raise UsageError(f"Positions are numbers, as in the list of the playlist: {exc}") from exc


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` when the action cannot have these arguments."""
    action, (_name, *rest), to = args.action, args.playlists, args.to
    counts = {"create": not rest, "rename": len(rest) == 1, "sort": len(rest) == 1}
    counts |= dict.fromkeys(("delete", "pin", "unpin", "cover"), True)
    if (
        not counts.get(action, bool(rest))
        or [to, args.into].count(None) != (1 if action == "move" else 2)
        or (args.reverse and action != "sort")
        or (args.image is not None) + args.no_image != (action == "cover")
        or (args.at is not None and args.into is None)
    ):
        raise UsageError(f"Usage: tarab playlist {USAGE[action]}")
    if action in ("move", "drop"):
        _positions(rest)


def _by_position(ctx: Context, name: str, positions: list[int]) -> None:
    """`move` and `drop`."""
    if ctx.args.into is not None:
        done = move_into(ctx.store, name, positions, ctx.args.into, ctx.args.at, ctx.dry_run)
        ctx.refresh(done.changed)
        ctx.out.emit(asdict(done), f"Moved from '{name}' to '{done.into}': {', '.join(done.moved)}")
        return
    if ctx.args.action == "move":
        files = entries.move(ctx.store, name, positions, ctx.args.to, ctx.dry_run)
        data, text = {"playlist": name, "moved": files}, "Moved in"
    else:
        files = entries.drop(ctx.store, name, positions, ctx.dry_run)
        data, text = {"playlist": name, "removed": files}, "Removed from"
    ctx.refresh([name])
    ctx.out.emit(data, f"{text} '{name}': {', '.join(files)}")


def run(ctx: Context) -> int:
    """
    Execute `playlist`.

    Players are not refreshed: a service would empty a playlist of that name which it already has.
    """
    check(ctx.args)
    action, (name, *rest) = ctx.args.action, ctx.args.playlists
    if action == "create":
        name = playlists.create(ctx.store, name, ctx.dry_run)
        ctx.out.emit({"playlist": name}, f"Created '{name}'.")
    elif action == "rename":
        old, new = playlists.rename(ctx.app, name, rest[0], ctx.dry_run)
        if not ctx.dry_run:
            ctx.refresh([new])
        ctx.out.emit({"playlist": new, "from": old}, f"Renamed '{old}' to '{new}'.")
    elif action == "delete":
        names = playlists.delete(ctx.app, [name, *rest], ctx.dry_run)
        text = "\n".join(f"Deleted '{n}'. To restore it: tarab undo {command_line([n])}" for n in names)
        ctx.out.emit({"deleted": names}, text)
    elif action in ("pin", "unpin"):
        names = playlists.keep_at_top(ctx.store, [name, *rest], action == "pin", ctx.dry_run)
        where = "at the top" if action == "pin" else "no longer at the top"
        ctx.out.emit({"playlists": names}, "\n".join(f"'{n}' is {where}." for n in names))
    elif action == "cover":
        _cover(ctx)
    elif action == "sort":
        name = ctx.store.resolve(name)
        entries.sort(ctx.app, name, rest[0], ctx.args.reverse, ctx.dry_run)
        ctx.refresh([name])
        ctx.out.emit({"playlist": name, "sorted": rest[0]}, f"Sorted '{name}' by {rest[0]}.")
    else:
        _by_position(ctx, ctx.store.resolve(name), _positions(rest))
    return 0


def _cover(ctx: Context) -> None:
    """Execute `playlist cover`."""
    store, args = ctx.store, ctx.args
    if args.no_image:
        names = playlist_covers.clear(store, args.playlists, ctx.dry_run)
        done = "shows the covers of its songs"
    else:
        names = playlist_covers.choose(store, args.playlists, args.image, ctx.dry_run)
        done = "has its own cover"
    ctx.out.emit(playlist_covers.told(store, names), "\n".join(f"'{n}' {done}." for n in names))


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run."""
    name, *rest = args.playlists
    texts = {
        "create": f"Create the playlist {name}",
        "rename": f"Rename {name} to {' '.join(rest)}",
        "delete": f"Delete {', '.join(args.playlists)}",
        "move": f"Move songs from {name} to {args.into}" if args.into else f"Move songs in {name}",
        "drop": f"Remove songs from {name}",
        "pin": f"Pin {', '.join(args.playlists)} to the top",
        "cover": f"Change the cover of {', '.join(args.playlists)}",
        "unpin": f"Unpin {', '.join(args.playlists)}",
        "sort": f"Sort {name} by {' '.join(rest).replace('_', ' ')}",
    }
    return texts[args.action]


COMMAND = register(
    CommandSpec(
        "playlist",
        "Create, rename, delete, pin or sort playlists, or give them a cover; move or drop songs by position",
        configure,
        run,
        check=check,
        title=title,
    )
)
