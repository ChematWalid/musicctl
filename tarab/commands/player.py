"""`tarab player`: control the player, its modes and its queue, and show what it plays."""

from __future__ import annotations

import argparse
import math
from dataclasses import asdict
from typing import Any

from ..errors import UsageError
from ..query.playing import random_order
from ..services import queue
from ..services.control import ACTIONS, LastTrackError, Status, act, last, status
from ..services.modes import MUTES, set_mode
from ..services.place import SHUFFLES
from ..services.player_settings import REPEATS
from ..ui.plural import count
from .base import CommandSpec, Context, register

NEEDS = {"seek": "a position in seconds, or +N or -N", "volume": "a number from 0 to 100"}
MODES = {"shuffle": SHUFFLES, "repeat": REPEATS, "mute": (*MUTES, "toggle")}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `player`."""
    actions = ["status", "last", *ACTIONS, *MODES, "queue"]
    p.add_argument(
        "action", nargs="?", choices=actions, default="status", metavar="ACTION", help=", ".join(actions)
    )
    p.add_argument(
        "values",
        nargs="*",
        metavar="VALUE",
        help="seek: SECONDS, +N or -N; volume: 0 to 100; "
        + "; ".join(f"{mode}: {'|'.join(values)} (none: the next one)" for mode, values in MODES.items())
        + "; queue: nothing to show it, or "
        + ", ".join(f"{verb} {values}".strip() for verb, values in queue.CHANGES.items()),
    )
    p.add_argument(
        "--player",
        default="",
        metavar="NAME",
        help="mpv, vlc... (default: the one Tarab started, else the one that plays)",
    )


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for values that do not fit the action."""
    action, values = args.action, args.values
    if action in MODES:
        if len(values) > 1 or (values and values[0] not in MODES[action]):
            raise UsageError(f"`player {action}` is {', '.join(MODES[action])}.")
    elif action == "queue":
        verb, *rest = values or [""]
        wanted = {"": 0, "jump": 1, "clear": 0, "undo": 0}.get(verb, len(rest))
        if verb and verb not in queue.CHANGES:
            raise UsageError(f"`player queue` can {', '.join(queue.CHANGES)}, not {verb!r}.")
        if (
            len(rest) != wanted
            or (verb == "remove" and not rest)
            or (verb == "move" and (len(rest) < 2 or not rest[-1].isdecimal()))
        ):
            raise UsageError(f"Use `player queue {f'{verb} {queue.CHANGES.get(verb, str())}'.strip()}`.")
    else:
        _number(action, values)


def _number(action: str, values: list[str]) -> float:
    """The value of `action`, 0 for those that take none."""
    if action not in NEEDS:
        if values:
            raise UsageError(f"`player {action}` takes no value.")
        return 0.0
    try:
        number = float(*values) if values else math.nan
    except (ValueError, TypeError):
        number = math.nan
    if not math.isfinite(number) or (action == "volume" and not 0 <= number <= 100):
        raise UsageError(f"`player {action}` needs {NEEDS[action]}.")
    return number


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def describe(now: Status) -> str:
    """One line for people."""
    if now.player is None:
        return "Nothing is playing."
    return f"{now.player}: stopped" if now.state == "stopped" else f"{now.player}: {now.state} {_song(now)}"


def _song(now: Status) -> str:
    times = "/".join(_clock(t) for t in (now.position, now.duration) if t is not None)
    volume = "" if now.volume is None else f", volume {now.volume}"
    track = " - ".join(x for x in (now.artist, now.title) if x) or "unknown song"
    return f"{track} [{times}]{volume}"


def _show_queue(ctx: Context) -> int:
    """Print what plays, what was before and what comes."""
    listing = queue.read(ctx.cfg)
    rows = _queue_rows(ctx, listing) if listing else []
    lines = [
        f"{'>' if row['current'] else '+' if row['added'] else ' '}{row['position']:4d}. {row['label']}"
        for row in rows
    ]
    ctx.out.emit(rows, "\n".join(lines) or "Nothing is playing.")
    return 0


def _queue_rows(ctx: Context, listing: queue.Listing) -> list[dict[str, Any]]:
    library, place = ctx.app.context(), listing.place
    tags = library.tags
    library.save()
    rows: list[dict[str, Any]] = []
    for i, song in enumerate(place.songs, start=1):
        artist, separator, title = song.label.partition(" - ")
        known = tags.get(song.file)
        rows.append(
            {
                "position": i,
                "id": f"{listing.prefix}{song.id}",
                "file": song.file if known else None,
                "label": song.label,
                "artist": artist if separator else "",
                "artists": list(known.artists) if known else [],
                "title": title if separator else song.label,
                "duration": known.duration if known else 0,
                "current": i == place.position,
                "turn": listing.turns.get(i),
                "added": song.id in place.added,
                "source": place.source.name if place.source else "",
            }
        )
    return rows


def _change_queue(ctx: Context, verb: str, values: list[str]) -> tuple[Status, str]:
    """Do it; returns the status after it and what to say."""
    if verb == "remove":
        return queue.remove(ctx.cfg, values), f"Removed {count(len(set(values)), 'song')} from the queue."
    if verb == "move":
        return queue.move(ctx.cfg, values[:-1], int(values[-1])), f"Moved to position {values[-1]}."
    if verb == "clear":
        return queue.clear(ctx.cfg), "Nothing comes after this song now."
    if verb == "undo":
        return queue.undo(ctx.cfg), "The last change of the queue is undone."
    now = queue.jump(ctx.cfg, values[0])
    return now, describe(now)


def _describe_mode(action: str, now: Status) -> str:
    value = now.muted if action == "mute" else getattr(now, action)
    return f"{action.capitalize()} is {('on' if value else 'off') if action == 'mute' else value}."


def _act(ctx: Context) -> int:
    action, values = ctx.args.action, ctx.args.values
    if action in MODES:
        value = "" if values == ["toggle"] else "".join(values)
        now = set_mode(ctx.cfg, action, value, random_order(ctx.app), ctx.args.player)
        ctx.out.emit(asdict(now), _describe_mode(action, now))
        return 0
    if action == "queue":
        now, text = _change_queue(ctx, values[0], values[1:])
        ctx.out.emit(asdict(now), text)
        return 0
    relative = action == "seek" and values[0].strip()[0] in "+-"
    try:
        now = act(ctx.cfg, action, _number(action, values), relative, ctx.args.player)
    except LastTrackError as end:
        ctx.out.emit(asdict(end.status), str(end))
        return 0
    ctx.out.emit(asdict(now), describe(now))
    return 0


def run(ctx: Context) -> int:
    """Execute `player`."""
    check(ctx.args)
    action, values = ctx.args.action, ctx.args.values
    if action == "last":
        song = last(ctx.cfg)
        ctx.out.emit(song and asdict(song), _song(song) if song else "Nothing was played yet.")
        return 0
    if action == "queue" and not values:
        return _show_queue(ctx)
    if action == "status" or ctx.dry_run:
        now = status(ctx.cfg, ctx.args.player)
        ctx.out.emit(asdict(now), describe(now))
        return 0
    return _act(ctx)


TITLES = {
    "pause": "Pause",
    "resume": "Resume playback",
    "toggle": "Pause or resume",
    "next": "Go to the next song",
    "previous": "Go to the previous song",
    "stop": "Stop playback",
}
"""What the activity log calls the actions that fail. Not `seek`, `volume` and the rest, which one does many times."""


COMMAND = register(
    CommandSpec(
        "player",
        "Show what plays; pause, skip, seek, volume, shuffle, repeat, mute, stop, and change the queue",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        check=check,
        kind="playback",
        title=lambda args: TITLES.get(args.action, ""),
    )
)
