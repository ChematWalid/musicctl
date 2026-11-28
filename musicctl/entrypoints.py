"""Console scripts besides `musicctl` itself."""

from __future__ import annotations

import sys

from .cli import main

SPOTIFY_SYNC_LOCK_TIMEOUT = "3600"


def spotify_sync(argv: list[str] | None = None) -> int:
    """
    `spotify-sync [flags]` == `musicctl --lock-timeout 3600 sync spotify [flags]`.

    Kept so the existing systemd unit and muscle memory keep working. The long lock
    timeout lets a timer-started sync wait for a running musicctl command.
    """
    args = sys.argv[1:] if argv is None else argv
    return main(["--lock-timeout", SPOTIFY_SYNC_LOCK_TIMEOUT, "sync", "spotify", *args])
