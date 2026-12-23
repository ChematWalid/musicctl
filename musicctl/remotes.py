"""
Services whose playlists can be read back, and the base state that makes a three-way comparison possible.

The base state (`<state_dir>/remotes/<service>/<playlist>.json`) lists the tracks that were seen in
the remote playlist after the last push or pull. Only a track listed there can count as removed by
the user: any other track missing remotely may simply never have been matched when it was pushed.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from .core.config import MusicConfig
from .core.fsutil import atomic_write_text
from .core.naming import sanitize_filename
from .errors import MusicctlError
from .platform.files import remove, replace
from .platform.reading import read_if_there
from .registry import Registry

log = logging.getLogger("musicctl")

UNFINISHED = -1


@dataclass(frozen=True)
class RemoteItem:
    """One entry of a remote playlist.

    Attributes:
        id: Track id on the service ("" when the service does not give it, e.g. a greyed-out video).
        artist: Artists joined with ", ", primary first.
        url: Where to download exactly this track ("" if only a search is possible).
        path: File path on the server ("" if unknown).
    """

    id: str
    title: str
    artist: str
    duration: int = 0
    url: str = ""
    path: str = ""


@dataclass(frozen=True)
class RemotePlaylist:
    """A complete remote playlist.

    Attributes:
        hidden: How many tracks the service counts but does not list (deleted or blocked ones).
    """

    id: str
    items: list[RemoteItem]
    hidden: int = 0


@runtime_checkable
class Remote(Protocol):
    """A service whose playlists can be pulled."""

    def fetch(self, cfg: MusicConfig, name: str, remote_id: str = "") -> RemotePlaylist:
        """
        Every track of the playlist `remote_id`, else of the one called `name`.

        Raises:
            MusicctlError: If it does not exist or could not be read completely.
        """
        ...

    def known_ids(self, cfg: MusicConfig) -> dict[str, str]:
        """Local filename -> track id on the service, as far as known."""
        ...

    def remember(self, cfg: MusicConfig, ids: dict[str, str]) -> None:
        """Add to `known_ids`, so a later push uses exactly the tracks that were pulled."""
        ...


REMOTES: Registry[Remote] = Registry("readable remote", "musicctl.remotes")


@dataclass(frozen=True)
class Base:
    """What a local and a remote playlist had in common after the last push or pull.

    Attributes:
        id: Remote playlist id.
        tracks: Local filename -> remote track id.
        hidden: `RemotePlaylist.hidden` at that time; `UNFINISHED` after a push that did not
            complete, when a missing track proves nothing.
    """

    id: str = ""
    tracks: dict[str, str] = field(default_factory=dict)
    hidden: int = UNFINISHED


def _base_path(state_dir: Path, remote: str, playlist: str) -> Path:
    return state_dir / "remotes" / remote / f"{playlist}.json"


def load_base(state_dir: Path, remote: str, playlist: str) -> Base:
    """The recorded base state; empty (so nothing counts as removed) if missing or damaged."""
    path = _base_path(state_dir, remote, playlist)
    if (text := read_if_there(path)) is None:
        return Base()
    try:
        data = json.loads(text)
        return Base(str(data["id"]), dict(data["tracks"]), int(data["hidden"]))
    except (ValueError, KeyError, TypeError) as exc:
        log.warning("Ignoring unreadable %s: %s", path, exc)
        return Base()


def save_base(state_dir: Path, remote: str, playlist: str, base: Base) -> None:
    """Record the base state."""
    text = json.dumps(asdict(base), indent=2, ensure_ascii=False)
    atomic_write_text(_base_path(state_dir, remote, playlist), text)


def known_playlists(state_dir: Path, remote: str) -> list[str]:
    """Local playlists pushed to or pulled from `remote` before."""
    return sorted(p.stem for p in (state_dir / "remotes" / remote).glob("*.json"))


def linked_remotes(state_dir: Path, playlist: str) -> list[str]:
    """Services `playlist` was pushed to or pulled from before."""
    return sorted(p.parent.name for p in (state_dir / "remotes").glob("*/*.json") if p.stem == playlist)


def move_bases(state_dir: Path, old: str, new: str) -> None:
    """Keep the base states of a renamed playlist; those of an earlier playlist called `new` are dropped."""
    forget_bases(state_dir, new)
    for remote in linked_remotes(state_dir, old):
        replace(_base_path(state_dir, remote, old), _base_path(state_dir, remote, new))


def forget_bases(state_dir: Path, playlist: str) -> None:
    """Drop the base states of `playlist`."""
    for remote in linked_remotes(state_dir, playlist):
        remove(_base_path(state_dir, remote, playlist))


def push_started(state_dir: Path, remote: str, playlist: str) -> None:
    """Call before changing a remote playlist: until `push_finished`, missing tracks prove nothing."""
    base = load_base(state_dir, remote, playlist)
    if base.id:
        save_base(state_dir, remote, playlist, Base(base.id, base.tracks, UNFINISHED))


def push_finished(
    state_dir: Path, remote: str, playlist: str, ids: dict[str, str], read: Callable[[], RemotePlaylist]
) -> None:
    """
    Record as base the pushed tracks (`ids`: filename -> id) that `read` finds in the remote playlist.

    What the service shows counts, not what was sent: it may have dropped tracks silently.
    """
    try:
        now = read()
    except MusicctlError as exc:
        log.warning(
            "Pushed '%s', but could not read it back (%s): removals on %s stay unknown until the next push.",
            playlist,
            exc,
            remote,
        )
        return
    seen = {item.id for item in now.items}
    tracks = {f: i for f, i in ids.items() if i in seen}
    save_base(state_dir, remote, playlist, Base(now.id, tracks, now.hidden))


def linked_playlist(state_dir: Path, remote: str, name: str, ids: dict[str, str]) -> str:
    """Id in `ids` (title -> id) of the playlist last pushed or pulled as `name`, else of that exact title."""
    last = load_base(state_dir, remote, name).id
    return last if last in ids.values() else ids.get(name, "")


def find_playlist(name: str, remote_id: str, ids: dict[str, str]) -> str:
    """
    Id of playlist `remote_id`, else `name`, in `ids` (title -> id); case and unsafe characters are ignored last.

    Raises:
        MusicctlError: If there is none.
    """
    if remote_id in ids.values():
        return remote_id
    wanted = sanitize_filename(name).casefold()
    similar = (pid for title, pid in ids.items() if sanitize_filename(title).casefold() == wanted)
    found = ids.get(name) or next(similar, "")
    if not found:
        raise MusicctlError(f"There is no playlist '{name}' on the server.")
    return found
