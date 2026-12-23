"""
`download_failures.json`: tracks that keep failing to download (removed upstream, region-locked...).

After `GIVE_UP_AFTER` consecutive failures a track is only retried once per
`RETRY_INTERVAL`, so daily syncs stay fast and do not report the same failures forever.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..download.same_song import add_command
from ..platform.reading import read_json_if_there
from ..sources.base import RemoteTrack

log = logging.getLogger("musicctl")

FILENAME = "download_failures.json"
GIVE_UP_AFTER = 3
RETRY_INTERVAL = timedelta(days=7)


@dataclass
class Failure:
    """
    Failure history of one track.

    Attributes:
        why: The reason, for people ("": it was not kept, as before 2026-12).
        url: The closest that was found instead ("": nothing).
        command: What adds another video as this song.
        source: Which source asked for it.
        artist / title: What the file has to be called, so that the next sync knows it.
    """

    label: str
    count: int
    last_attempt: str
    why: str = ""
    url: str = ""
    playlist: str = ""
    command: str = ""
    source: str = ""
    artist: str = ""
    title: str = ""

    def told(self) -> dict[str, str]:
        """For `--json`: what a program needs to say so, and to add another video as this song."""
        names = ("why", "url", "playlist", "command", "artist", "title")
        return {"song": self.label} | {name: getattr(self, name) for name in names}

    @classmethod
    def of(cls, track: RemoteTrack, source: str, count: int = 0, last_attempt: str = "") -> Failure:
        """`track`, with the reason that its `trouble` has."""
        artist = ", ".join(track.artists)
        return cls(
            label=track.expected_stem,
            count=count,
            last_attempt=last_attempt,
            why=track.trouble.why or "nothing was found, or it could not be downloaded",
            url=track.trouble.url,
            playlist=track.playlist,
            command=add_command(track.trouble.url, (artist, track.title), track.playlist),
            source=source,
            artist=artist,
            title=track.title,
        )

    def describe(self) -> str:
        """The song, why it is not there, and what to do."""
        why = self.why or "it could not be downloaded"
        other = "the closest result" if self.url else "a video by its link"
        return f"{self.label}: {why}." + (f" To add {other}: {self.command}" if self.command else "")


class FailureLog:
    """Per-track failure counts keyed by source id."""

    def __init__(self, state_dir: Path, now: datetime | None = None) -> None:
        self.path = state_dir / FILENAME
        self.now = now or datetime.now(UTC)
        self.items: dict[str, Failure] = {}
        try:
            raw = read_json_if_there(self.path, {})
            self.items = {k: Failure(**v) for k, v in raw.items()}
        except (ValueError, TypeError) as exc:
            log.warning("Resetting unreadable %s: %s", self.path, exc)

    def should_skip(self, source_id: str) -> bool:
        """True for a track that failed repeatedly and was tried within the retry interval."""
        failure = self.items.get(source_id)
        if failure is None or failure.count < GIVE_UP_AFTER:
            return False
        return self.now - datetime.fromisoformat(failure.last_attempt) < RETRY_INTERVAL

    def is_known(self, source_id: str) -> bool:
        """Whether the track has failed before."""
        return source_id in self.items

    def record_failure(self, track: RemoteTrack, source: str) -> Failure:
        """Count another failed attempt."""
        previous = self.items.get(track.source_id)
        failure = self.items[track.source_id] = Failure.of(
            track, source, (previous.count if previous else 0) + 1, self.now.isoformat(timespec="seconds")
        )
        return failure

    def forget(self, source: str, fetched: Collection[str], missing: Collection[str], complete: bool) -> None:
        """
        Drop the songs that are there by now, and if `complete` those that no playlist of `source` has any more.

        Args:
            fetched: The ids of all songs that the source named.
            missing: Those of them that are not in the library.

        Entries of older versions do not name their source, so they count as of this one.
        """
        for key, failure in list(self.items.items()):
            left = complete and failure.source in (source, "") and key not in fetched
            if left or (key in fetched and key not in missing):
                del self.items[key]

    def record_success(self, source_id: str) -> None:
        """Forget a track that finally downloaded."""
        self.items.pop(source_id, None)

    def save(self) -> None:
        """Persist the log."""
        data = {k: vars(v) for k, v in sorted(self.items.items())}
        atomic_write_text(self.path, json.dumps(data, indent=2, ensure_ascii=False))
