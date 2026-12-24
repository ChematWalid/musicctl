"""The song that was asked for, from a search: a video that is it, or the closest ones to choose from."""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig
from ..core.models import TrackResult
from ..core.same_song import Recording
from ..errors import DownloadError, MusicctlError
from ..platform.files import remove
from ..platform.programs import command_line
from ..services.song_address import read_video_id
from ..smart.tags import read_tags
from .patience import YouTubeRefusesError
from .progress import ProgressCallback
from .providers import NO_NETWORK, OFFLINE
from .video_titles import NAMES_IN_OTHER_LETTERS, OTHER_LETTERS, Video, difference_of, is_sure, pick
from .ytdlp import download_via_ytdlp, search_videos

log = logging.getLogger("musicctl")

SHOWN = 5
"""How many results there are to choose from."""
NO_REASON = "another title or artist"
"""Of a search by some words it says nothing: they are no name to compare with."""
NOT_COMPARED = (OTHER_LETTERS, NAMES_IN_OTHER_LETTERS)
"""Reasons that do not say that it is another song, the better one first."""
TRIES = 3
"""How many results that are the song are tried, when one is gone or blocked."""
OTHER_ALBUM = re.compile(
    r"\blive (?:at|in|from|on)\b|[(\[]live\b|\b(?:unplugged|karaoke|tribute)\b", re.IGNORECASE
)
"""Albums whose songs are other recordings, even when their titles do not say so."""


@dataclass(frozen=True)
class Choice:
    """A result that is not what was asked for, as far as its names and length say.

    Attributes:
        url: To add it all the same.
        why: What is different, for people ("" when only some words were searched).
    """

    title: str
    channel: str
    seconds: int
    url: str
    why: str


def _distance(choice: Choice) -> int:
    """How far a result is from what was asked for: first those that may be it, last other titles."""
    if choice.why in NOT_COMPARED:
        return NOT_COMPARED.index(choice.why)
    return len(NOT_COMPARED) + choice.why.startswith("another title")


class NoSameSongError(MusicctlError):
    """
    A search found nothing that is the song.

    Attributes:
        names: Artist and title of the song (empty when they are not known).
        choices: The closest results: first those whose title cannot be compared, last other titles.
    """

    def __init__(self, song: str, names: tuple[str, str], choices: Iterable[Choice]) -> None:
        self.names = names
        self.choices = sorted(choices, key=_distance)[:SHOWN]
        if not any(names):
            return super().__init__(f"No result is surely “{song}”." + " Choose one." * bool(self.choices))
        text = f"No search result is “{song}”."
        if self.choices:
            best = self.choices[0]
            text += f" The closest: “{best.title}” by {best.channel or 'nobody named'} ({best.why})."
        super().__init__(text)


def add_command(url: str, names: tuple[str, str], playlist: str) -> str:
    """
    The command that adds the video `url` ("": one that the user has to find) as the song `names`.

    With these names, the file is found again by what asked for the song, such as the next sync.
    """
    named = [f"--{option}={name}" for option, name in zip(("artist", "title"), names, strict=True) if name]
    return command_line(["musicctl", "add", url or "LINK", *named, "-p", playlist or "PLAYLIST"])


def refusal(song: str, error: Exception) -> dict[str, Any]:
    """
    For `--json`: a `song` that was not downloaded, why, and other results to choose from.

    `artist` and `title` are what the file has to be called to be found again, as in `add_command`. `later`: there is
    nothing wrong with the song, YouTube refuses this computer.
    """
    (artist, title), choices = ("", ""), []
    if isinstance(error, NoSameSongError):
        (artist, title), choices = error.names, [asdict(choice) for choice in error.choices]
    later = isinstance(error, YouTubeRefusesError)
    return {
        **{"song": song, "why": str(error), "artist": artist, "title": title, "choices": choices},
        "later": later,
    }


def way_out(error: Exception, playlist: str) -> dict[str, str]:
    """The `extra` of a message about a song that was not downloaded: a terminal shows the command that adds it."""
    if not isinstance(error, NoSameSongError):
        return {}
    url = error.choices[0].url if error.choices else ""
    return {"command": add_command(url, error.names, playlist)}


def _choice(video: Video, why: str) -> Choice:
    why = "" if why == NO_REASON else why
    return Choice(video.title, video.channel, round(video.seconds), video.url if video.id else "", why)


def check_file(path: Path, wanted: Recording) -> Choice | None:
    """What the file `path` is instead of `wanted`, by its tags (None: it is that, or its tags do not say)."""
    tags = read_tags(path)
    if not tags.title:
        return None
    found = Video(read_video_id(path), tags.title, tags.artist, tags.duration)
    why = difference_of(wanted, found)
    if (
        not why
        and OTHER_ALBUM.search(tags.album)
        and not OTHER_ALBUM.search(f"{wanted.title} {wanted.album}")
    ):
        why = f"it is from the album “{tags.album}”"
    if why == OTHER_LETTERS and is_sure(wanted, found):
        return None
    return _choice(found, why) if why else None


def drop_new(path: Path, before: Collection[str]) -> None:
    """Delete `path` and its lyrics, but nothing whose name is in `before`: that was in the library already."""
    for file in (path, path.with_suffix(".lrc")):
        if file.name not in before:
            remove(file, missing_ok=True)


def _search(cfg: MusicConfig, song: str) -> list[Video]:
    """What YouTube finds. Raises `MusicctlError` when it cannot be reached."""
    try:
        return search_videos(song, cfg)
    except DownloadError as exc:
        if OFFLINE.search(str(exc)):
            raise MusicctlError(NO_NETWORK) from exc
        raise


def download_same_song(
    cfg: MusicConfig,
    song: str,
    wanted: Recording,
    names: tuple[str, str],
    refused: Iterable[Choice] = (),
    on_progress: ProgressCallback | None = None,
) -> TrackResult:
    """
    Search YouTube for `song` and download the surest result that is the recording `wanted`.

    When that one cannot be downloaded, the next ones that fit are tried.

    Args:
        names: Artist and title for the name of the file (empty: those of the video).
        refused: What was found elsewhere, to choose from if there is nothing here.

    Raises:
        NoSameSongError: If no result is that song. Nothing is downloaded then.
        DownloadError: If none that is could be downloaded.
        YouTubeRefusesError: If YouTube refuses this computer.
    """
    if on_progress:
        on_progress(2.0, "Searching YouTube")
    videos = _search(cfg, song)
    fitting, reasons = pick(wanted, videos)
    if not fitting:
        found = [_choice(video, why) for video, why in zip(videos, reasons, strict=True)]
        raise NoSameSongError(song, names, [*refused, *found])
    problems = []
    for video in fitting[:TRIES]:
        log.debug("Taking %s (%s) for %s", video.url, video.title, song)
        try:
            return download_via_ytdlp(video.url, cfg, *names, on_progress=on_progress)
        except DownloadError as exc:
            log.info("%s cannot be downloaded: %s", video.url, last_line(exc))
            problems.append(f"{video.url}: {last_line(exc)}")
    raise DownloadError("No video of the song could be downloaded. " + "; ".join(problems))


def last_line(error: Exception) -> str:
    """The end of what a program said when it failed, which is where the reason stands."""
    return str(error).strip().rpartition("\n")[2]
