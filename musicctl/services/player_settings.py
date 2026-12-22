"""What the next player takes over from the last one: `<state_dir>/player.json`."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

from ..core.fsutil import atomic_write_text

log = logging.getLogger("musicctl")

FILENAME = "player.json"


@dataclass(frozen=True)
class PlayerSettings:
    """What the user chose in a player.

    Attributes:
        volume: 0 to 100; None: never chosen, so the player's own configuration counts.
    """

    volume: int | None = None


def load(state_dir: Path) -> PlayerSettings:
    """The saved settings; without a readable file the defaults."""
    path = state_dir / FILENAME
    try:
        volume = json.loads(path.read_text(encoding="utf-8"))["volume"]
        return PlayerSettings(None if volume is None else min(100, max(0, int(volume))))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, LookupError, OverflowError) as exc:
        log.warning("Ignoring %s: %s", path, exc)
    return PlayerSettings()


def save(state_dir: Path, settings: PlayerSettings) -> None:
    """Keep `settings`. A file that cannot be written is a warning: the music goes on."""
    try:
        atomic_write_text(state_dir / FILENAME, json.dumps(asdict(settings)))
    except OSError as exc:
        log.warning("The player's settings are not saved: %s", exc)
