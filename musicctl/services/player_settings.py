"""What the next player takes over from the last one: `<state_dir>/player.json`."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal

from ..core.fsutil import atomic_write_text
from ..errors import UnreadableError
from ..platform.reading import read_text
from .place import SHUFFLES, Shuffle

log = logging.getLogger("musicctl")

FILENAME = "player.json"
Repeat = Literal["off", "all", "one"]
REPEATS: tuple[Repeat, ...] = ("off", "all", "one")


@dataclass(frozen=True)
class PlayerSettings:
    """What the user chose in a player. None: never chosen, so the player's own configuration counts.

    Attributes:
        volume: 0 to 100.
    """

    volume: int | None = None
    muted: bool | None = None
    repeat: Repeat | None = None
    shuffle: Shuffle = "off"


def _read(data: Any) -> PlayerSettings:
    volume, repeat = data.get("volume"), data.get("repeat")
    return PlayerSettings(
        None if volume is None else min(100, max(0, int(volume))),
        None if data.get("muted") is None else bool(data["muted"]),
        repeat if repeat in REPEATS else None,
        data.get("shuffle") if data.get("shuffle") in SHUFFLES else "off",
    )


def load(state_dir: Path) -> PlayerSettings:
    """The saved settings; without a readable file the defaults."""
    try:
        return _load(state_dir)
    except UnreadableError as exc:
        log.warning("%s", exc)
        return PlayerSettings()


def _load(state_dir: Path) -> PlayerSettings:
    """The same, for changing them. Raises `UnreadableError`: then the defaults must not take their place."""
    path = state_dir / FILENAME
    try:
        return _read(json.loads(read_text(path)))
    except FileNotFoundError:
        pass
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        log.warning("Ignoring %s: %s", path, exc)
    return PlayerSettings()


def update(state_dir: Path, **changes: Any) -> None:
    """Keep these fields of `PlayerSettings`. A file that cannot be written is a warning: the music goes on."""
    try:
        before = _load(state_dir)
        after = replace(before, **changes)
        if after != before:
            atomic_write_text(state_dir / FILENAME, json.dumps(asdict(after)))
    except (OSError, UnreadableError) as exc:
        log.warning("The player's settings are not saved: %s", exc)
