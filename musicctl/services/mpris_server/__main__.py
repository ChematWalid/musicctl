"""The process: from the start of the player to its end."""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any

from dbus_fast import DBusFastError, Message, NameFlag
from dbus_fast.aio import MessageBus

from ...core.config import MusicConfig, load_config
from ...errors import MusicctlError
from ...platform.media import BUS_PREFIX, OBJECT, OWN_NAME, session_bus
from ..control import MpvControl
from ..player import Started, started_players
from .player import Player
from .root import Root

log = logging.getLogger("musicctl")

SETTLE_SECONDS = 0.05
"""mpv announces a new song in several steps."""
SOCKET_SECONDS = 10.0


async def _ask_bus(bus: MessageBus, member: str, *text: str) -> Any:
    """What the bus itself answers to a question about names."""
    name, path = "org.freedesktop.DBus", "/org/freedesktop/DBus"
    signature = "s" * len(text)
    message = Message(
        destination=name, path=path, interface=name, member=member, signature=signature, body=[*text]
    )
    return (await bus.call(message)).body[0]


async def _has_plugin(bus: MessageBus, pid: int) -> bool:
    """Whether mpv itself, the process `pid`, is on the bus: the plugin mpv-mpris does that."""
    names = [n for n in await _ask_bus(bus, "ListNames") if n.startswith(f"{BUS_PREFIX}mpv")]
    return pid in [await _ask_bus(bus, "GetConnectionUnixProcessID", name) for name in names]


async def serve(cfg: MusicConfig, started: Started) -> None:
    """
    Offer `started` on the bus until it ends, or is there without us.

    The newest player gets the name; an older one waits, and has it again afterwards. A plugin of mpv may come
    later than this program. `Stop` still gets its answer.
    """
    control = MpvControl(cfg, started)
    [pid] = control.ask(("get_property", "pid"))
    bus = await MessageBus(bus_address=session_bus()).connect()
    loop, changed, ended = asyncio.get_running_loop(), asyncio.Event(), threading.Event()

    def wake() -> None:
        loop.call_soon_threadsafe(changed.set)

    watching = asyncio.create_task(asyncio.to_thread(control.watch, wake, ended))
    watching.add_done_callback(lambda _: changed.set())
    try:
        player = Player(cfg, control)
        await player.refresh()
        bus.export(OBJECT, Root(player))
        bus.export(OBJECT, player)
        if not await _has_plugin(bus, pid):
            await bus.request_name(OWN_NAME, NameFlag.ALLOW_REPLACEMENT | NameFlag.REPLACE_EXISTING)
        while not watching.done():
            await changed.wait()
            await asyncio.sleep(SETTLE_SECONDS)
            changed.clear()
            if await _has_plugin(bus, pid):
                break
            await player.refresh()
        async with player.turn:
            pass
        await bus.release_name(OWN_NAME)
    finally:
        ended.set()
        bus.disconnect()


def _started(cfg: MusicConfig, folder: Path) -> Started | None:
    """The player with these files, once its socket is there."""
    deadline = time.monotonic() + SOCKET_SECONDS
    while time.monotonic() < deadline:
        started = next((p for p in started_players(cfg) if p.folder == folder), None)
        if started is None or started.socket.exists():
            return started
        time.sleep(SETTLE_SECONDS)
    return None


def main() -> int:
    """Returns the exit code. What goes wrong is printed: `start.py` keeps it in a file."""
    logging.basicConfig(format="%(levelname)s: %(message)s")
    config, folder = sys.argv[1:]
    try:
        cfg = load_config(Path(config) if config else None, must_exist=False)
        if started := _started(cfg, Path(folder)):
            asyncio.run(serve(cfg, started))
    except (MusicctlError, DBusFastError, OSError, EOFError, ValueError) as exc:
        log.error("Media keys do not reach the player: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
