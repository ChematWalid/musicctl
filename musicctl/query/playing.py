"""What the command and the stage `play` have in common: their options, and what they do with songs."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from ..app import App
from ..core.models import PlaylistEntry
from ..core.store import PlaylistStore
from ..errors import UsageError
from ..services import player_settings, queue
from ..services.control import play, play_in_background
from ..services.place import ALBUM_ARTIST, SHUFFLES, SOURCE_KINDS, Draw, Place, Source, arranged, begin
from ..services.player import choose_player
from ..services.shuffle import drawer


def add_options(p: argparse.ArgumentParser) -> None:
    """`--start`, `--song`, `--shuffle`, `--next`, `--queue`, `--source` and `--background`."""
    p.add_argument("--start", type=int, metavar="N", help="Begin with the N-th song (from 1)")
    p.add_argument(
        "--song",
        default="",
        metavar="FILE",
        help="Begin with this file: where the list has changed, the one nearest to --start",
    )
    p.add_argument(
        "--shuffle",
        nargs="?",
        const="on",
        metavar="|".join(SHUFFLES),
        help="In random order, or a smart one that prefers what was not heard lately; stays on for the next "
        "lists (default: as it is set, see `musicctl player shuffle`)",
    )
    where = p.add_mutually_exclusive_group()
    where.add_argument("--next", action="store_true", help="Play after the present song, without a break")
    where.add_argument(
        "--queue", action="store_true", help="Play after the present song and all that was queued"
    )
    p.add_argument(
        "--source",
        metavar="KIND:NAME",
        help="What to show as the source of the songs, if it is not what they are picked from: library, "
        + ", ".join(f"{kind}:NAME" for kind in SOURCE_KINDS if kind != "library")
        + f"; album:NAME{ALBUM_ARTIST}ARTIST tells albums with one name apart",
    )
    p.add_argument(
        "--background",
        action="store_true",
        help="Return at once, without a window; replaces what musicctl played before and pauses other "
        "players (see `musicctl player`)",
    )


def check_options(args: argparse.Namespace) -> None:
    """Raises `UsageError` for options that do not fit together."""
    if args.shuffle not in (None, *SHUFFLES):
        raise UsageError(f"--shuffle is {', '.join(SHUFFLES)}, not {args.shuffle!r}.")
    if args.source:
        Source.parse(args.source)
    if (args.next or args.queue) and (args.shuffle or args.song or args.start is not None):
        raise UsageError("--next and --queue add to what plays: they take no --start, --song or --shuffle.")


def source_of(stage: str, args: argparse.Namespace, store: PlaylistStore) -> Source:
    """What a pipeline that begins with `stage` plays: sorted or filtered, the songs still come from there."""
    if stage == "search" and args.playlist:
        return Source("playlist", store.resolve(args.playlist))
    if stage == "search":
        return Source("search", " ".join(args.words))
    if stage in ("artist", "album"):
        return Source("artist" if stage == "artist" else "album", " ".join(args.name))
    names = args.playlists if stage in ("list", "from") else []
    if stage == "library" or (stage == "list" and not names):
        return Source("library")
    if stage == "from" and names == ["library"] and "library" not in args.quoted:
        return Source("library")
    return Source("playlist", store.resolve(names[0])) if len(names) == 1 else Source("query")


def random_order(app: App) -> Draw:
    """Draws orders with the plays and tags of the library."""
    return drawer(app.context)


def queued(app: App, args: argparse.Namespace, entries: Sequence[PlaylistEntry]) -> bool:
    """With `--next` or `--queue`, add the songs to what plays. Returns False if they are to be played instead."""
    return (args.next or args.queue) and queue.add(app.cfg, entries, "next" if args.next else "queue")


def _start(args: argparse.Namespace, entries: Sequence[PlaylistEntry]) -> int | None:
    """The place of the song to begin with, from 1; None if none was named."""
    wanted: int | None = args.start
    if not args.song:
        return wanted
    places = [i for i, entry in enumerate(entries, 1) if entry.filename == args.song]
    if not places:
        raise UsageError(f"The list does not have the song {args.song}.")
    return min(places, key=lambda place: abs(place - (wanted or 1)))


def place_for(app: App, args: argparse.Namespace, entries: Sequence[PlaylistEntry], source: Source) -> Place:
    """
    Where to begin in `entries`, in the order of the shuffle mode.

    Args:
        source: Where they come from, unless `--source` says it.

    Raises:
        UsageError: For a bad `--start` or `--song`.
    """
    source = Source.parse(args.source) if args.source else source
    mode = next((m for m in SHUFFLES if m == args.shuffle), player_settings.load(app.cfg.state_dir).shuffle)
    return begin(entries, _start(args, entries), mode, random_order(app), source)


def resumed(app: App, place: Place) -> Place:
    """`place` in the order of the shuffle mode, which may have changed since."""
    mode = player_settings.load(app.cfg.state_dir).shuffle
    return place if mode == place.shuffle else arranged(place, mode, random_order(app))


def start(app: App, args: argparse.Namespace, place: Place) -> tuple[str, int]:
    """Play `place`. Returns the player and, unless it runs in the background, its exit code."""
    player = choose_player(app.cfg, args.player or "")
    if args.background:
        play_in_background(app.cfg, player, place)
        return player, 0
    return player, play(app.cfg, player, place)
