"""`musicctl player`: control the player and show what it plays."""

from __future__ import annotations

import argparse
import math
from dataclasses import asdict

from ..errors import UsageError
from ..services.control import ACTIONS, LastTrackError, Status, act, last, status
from .base import CommandSpec, Context, register

NEEDS = {"seek": "a position in seconds, or +N or -N", "volume": "a number from 0 to 100"}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `player`."""
    p.add_argument("action", nargs="?", choices=["status", "last", *ACTIONS], default="status")
    p.add_argument("value", nargs="?", help="seek: SECONDS, +N or -N; volume: 0 to 100")
    p.add_argument(
        "--player",
        default="",
        metavar="NAME",
        help="mpv, vlc... (default: the one musicctl started, else the one that plays)",
    )


def _number(action: str, text: str | None) -> float:
    """The value of `action`, 0 for those that take none."""
    if action not in NEEDS:
        if text is not None:
            raise UsageError(f"`player {action}` takes no value.")
        return 0.0
    try:
        number = float(text or "")
    except ValueError:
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
    track = " - ".join(x for x in (now.artist, now.title) if x) or "unknown track"
    return f"{track} [{times}]{volume}"


def run(ctx: Context) -> int:
    """Execute `player`."""
    action, text = ctx.args.action, ctx.args.value
    value = _number(action, text)
    if action == "last":
        song = last(ctx.cfg)
        ctx.out.emit(song and asdict(song), _song(song) if song else "Nothing was played yet.")
        return 0
    if action == "status" or ctx.dry_run:
        now = status(ctx.cfg, ctx.args.player)
    else:
        relative = action == "seek" and text.strip()[0] in "+-"
        try:
            now = act(ctx.cfg, action, value, relative, ctx.args.player)
        except LastTrackError as end:
            ctx.out.emit(asdict(end.status), str(end))
            return 0
    ctx.out.emit(asdict(now), describe(now))
    return 0


TITLES = {
    "pause": "Pause",
    "resume": "Resume playback",
    "toggle": "Pause or resume",
    "next": "Go to the next song",
    "previous": "Go to the previous song",
    "stop": "Stop playback",
}
"""What the activity log calls the actions that fail. Not `seek` and `volume`: one drag of a slider is many of them."""


COMMAND = register(
    CommandSpec(
        "player",
        "Show what plays or played last; pause, resume, skip, seek, set the volume or stop",
        configure,
        run,
        mutates=False,
        check=lambda args, interactive: _number(args.action, args.value),
        kind="playback",
        title=lambda args: TITLES.get(args.action, ""),
    )
)
