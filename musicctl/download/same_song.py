"""The song that was asked for, from a search: a video that is it, or the closest ones to choose from."""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path

from ..core.config import MusicConfig
from ..core.models import TrackResult
from ..core.same_song import Recording
from ..errors import MusicctlError
from ..platform.files import remove
from ..services.song_address import read_video_id
from ..smart.tags import read_tags
from .progress import ProgressCallback
from .video_titles import Video, difference_of, pick
from .ytdlp import download_via_ytdlp, search_videos

log = logging.getLogger("musicctl")

SHOWN = 5
"""How many results there are to choose from."""
OTHER_ALBUM = re.compile(
    r"\blive (?:at|in|from|on)\b|[(\[]live\b|\b(?:unplugged|karaoke|tribute)\b", re.IGNORECASE
)
"""Albums whose songs are other recordings, even when their titles do not say so."""


@dataclass(frozen=True)
class Choice:
    """A result that is not what was asked for, as far as its names and length say.

    Attributes:
        url: To add it all the same.
        why: What is different, for people.
    """

    title: str
    channel: str
    seconds: int
    url: str
    why: str


class NoSameSongError(MusicctlError):
    """A search found nothing that is the song; `choices` are the closest results."""

    def __init__(self, song: str, choices: Iterable[Choice]) -> None:
        self.choices = sorted(choices, key=lambda choice: "title" in choice.why)[:SHOWN]
        text = f"No search result is “{song}”."
        if self.choices:
            best = self.choices[0]
            text += (
                f" The closest: “{best.title}” by {best.channel or 'nobody named'} ({best.why}), {best.url}"
            )
        super().__init__(text)


def _choice(video: Video, why: str) -> Choice:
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
    return _choice(found, why) if why else None


def drop_new(path: Path, before: Collection[str]) -> None:
    """Delete `path` and its lyrics, but nothing whose name is in `before`: that was in the library already."""
    for file in (path, path.with_suffix(".lrc")):
        if file.name not in before:
            remove(file, missing_ok=True)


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

    Args:
        names: Artist and title for the name of the file (empty: those of the video).
        refused: What was found elsewhere, to choose from if there is nothing here.

    Raises:
        NoSameSongError: If no result is that song. Nothing is downloaded then.
    """
    if on_progress:
        on_progress(2.0, "Searching YouTube")
    videos = search_videos(song)
    video, reasons = pick(wanted, videos)
    if video is None:
        found = [_choice(video, why) for video, why in zip(videos, reasons, strict=True)]
        raise NoSameSongError(song, [*refused, *found])
    log.debug("Taking %s (%s) for %s", video.url, video.title, song)
    return download_via_ytdlp(video.url, cfg, *names, on_progress=on_progress)
