"""Listening to songs that are not in the library: mpv streams them, and the list that played waits."""

from __future__ import annotations

import re
import tempfile
from collections.abc import Sequence

from ...core.config import MusicConfig
from ...core.lock import library_lock
from ...errors import MusicctlError, UsageError
from .. import player_settings
from ..place import Place, Song
from ..player import STREAM, require_installed, spawn, started_players
from .actions import pause_others
from .mpv import MpvControl
from .start import LOCK_FILENAME, START_SECONDS, offer_media_keys, play, read_output, wait_until_playing

LOAD_SECONDS = 25.0
OFFLINE = re.compile(
    r"name resolution|resolve host|unreachable|getaddrinfo|Connection refused|timed out", re.I
)
GONE = re.compile(
    r"video (is )?(unavailable|not available|private)|private video|been removed|blocked|confirm your age",
    re.I,
)


def why(printed: str) -> str:
    """What to tell the user when mpv printed this and played nothing."""
    if OFFLINE.search(printed):
        return "YouTube does not answer. Is there a network?"
    if GONE.search(printed):
        return "This song is blocked or gone on YouTube."
    said = re.findall(r"ERROR: (.+)", printed)
    reason = f" ({said[-1].strip()})" if said else ""
    return (
        f"yt-dlp cannot play this song{reason}. It may be too old for YouTube: "
        "update it with `uv tool upgrade yt-dlp`, or with your package manager."
    )


def preview(cfg: MusicConfig, songs: Sequence[tuple[str, str]], start: int | None, background: bool) -> int:
    """
    Stream songs in mpv. Nothing is saved, and they count as no plays.

    In the background, what plays goes on until the first song is ready; then it waits, and is there again
    when the preview ends.

    Args:
        songs: Link (from `download.providers.video_url`) and `Artist - Title`, "" if it is not known.
        start: The one to begin with, from 1.

    Returns:
        The player's exit code, 0 in the background.

    Raises:
        UsageError: If there is no such song.
        MusicctlError: If the song cannot be played.
    """
    if start is not None and not 1 <= start <= len(songs):
        raise UsageError(f"There is no song {start} to start with.")
    place = Place(tuple(Song(i, STREAM + url, label) for i, (url, label) in enumerate(songs, 1)), start or 1)
    require_installed("mpv")
    if not background:
        return play(cfg, "mpv", place, preview=True)
    with (
        library_lock(cfg.state_dir, timeout=3 * START_SECONDS, filename=LOCK_FILENAME),
        tempfile.TemporaryFile() as output,
    ):
        for old in started_players(cfg):
            if old.preview:
                old.terminate()
        settings = player_settings.load(cfg.state_dir)
        proc, started = spawn(cfg, "mpv", place, settings, output, preview=True)
        try:
            wait_until_playing(
                cfg, proc, started, output, lambda now: now.position is not None, seconds=LOAD_SECONDS
            )
            pause_others(cfg, {started.pid})
            MpvControl(cfg, started).send("resume", 0)
        except MusicctlError as exc:
            started.terminate()
            printed = read_output(output).decode(errors="replace")
            if "ytdl_hook" not in printed:  # no audio device, for example
                raise
            raise MusicctlError(why(printed)) from exc
        except BaseException:
            started.terminate()
            raise
        offer_media_keys(cfg, started)
    return 0
