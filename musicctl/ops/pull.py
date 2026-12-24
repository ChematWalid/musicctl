"""Three-way comparison of a local playlist with its copy on a service, and pulling the changes."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path, PurePath
from typing import Any

from ..core.manifest import pin_tracks, unpin_track
from ..core.merged import merged_files
from ..core.models import PlaylistEntry
from ..core.store import PlaylistStore
from ..download.local import find_track
from ..remotes import REMOTES, Base, RemoteItem, RemotePlaylist, load_base, save_base
from ..smart.context import Candidate
from ..ui.planned import Planned, planned
from ..ui.plural import count
from ..ui.progress import ProgressTracker
from .playlists import Wanted
from .tracks import counted, localize, still_there


class Matcher:
    """Finds the local files of remote tracks: by known id, then file name, then artist and title."""

    def __init__(self, store: PlaylistStore, known: dict[str, str]) -> None:
        self.tracks_dir = store.cfg.tracks_dir
        self.by_id: dict[str, set[str]] = defaultdict(set)
        for filename, item_id in known.items():
            self.by_id[item_id].add(filename)

    @cached_property
    def library(self) -> dict[str, Path]:
        """Every file in `Tracks/`."""
        return {p.name: p for p in self.tracks_dir.iterdir()} if self.tracks_dir.is_dir() else {}

    def among(self, item: RemoteItem, files: dict[str, Path]) -> set[str]:
        """The `files` (by name) that are `item`."""
        same = self.by_id.get(item.id, set()) if item.id else set()
        if found := {f for f in (*same, PurePath(item.path).name) if f in files}:
            return found
        match = find_track(files.values(), item.artist.split(",")[0].strip(), item.title)
        return {match.name} if match else set()

    def candidate(self, item: RemoteItem) -> Candidate:
        """`item` as a track; `filename` is empty when the library does not have it."""
        filename = min(self.among(item, self.library), default="")
        label = f"{item.artist} - {item.title}" if item.artist else item.title
        return Candidate(filename, label, item.artist, item.title, item.duration, 0, url=item.url)


@dataclass
class Comparison:
    """A local playlist, its remote copy, and what they had in common after the last push or pull.

    Attributes:
        shared: Local file -> remote id of the tracks in both.
        added: Tracks only in the remote playlist: `(remote id, track)`.
        removed: Local files that were in the remote playlist and no longer are.
        removed_locally: Files still in the remote playlist that were removed here since.
        only_local: Local files never seen in the remote playlist (new here, or not found when pushed).
        hidden: Remote entries that could not be identified.
    """

    remote: str
    playlist: str
    fetched: RemotePlaylist
    base: Base
    shared: dict[str, str] = field(default_factory=dict)
    added: list[tuple[str, Candidate]] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    removed_locally: list[str] = field(default_factory=list)
    only_local: list[str] = field(default_factory=list)
    hidden: int = 0

    @property
    def certain(self) -> bool:
        """Whether `removed` is proven: no entry became unreadable since, and the last push finished."""
        return self.hidden <= self.base.hidden

    def dropped(self, remove: bool) -> list[str]:
        """Local files that a pull takes out of the playlist: only if asked to, and if they are proven."""
        return self.removed if remove and self.certain else []

    def changes(self, remove: bool) -> list[Planned]:
        """What a pull would change here."""
        new = [t.label for _id, t in self.added]
        missing = [t.label for _id, t in self.added if not t.filename]
        gone = [Path(file).stem for file in self.dropped(remove)]
        return [
            *planned(f"download {count(len(missing), 'song')}", missing),
            *planned(f"add {count(len(new), 'song')} to {self.playlist}", new),
            *planned(f"remove {count(len(gone), 'song')} from {self.playlist}", gone, deletes=True),
        ]

    def payload(self) -> dict[str, Any]:
        """For `--json`."""
        return {
            "remote": self.remote,
            "playlist": self.playlist,
            "shared": list(self.shared),
            "only_remote": [{"label": t.label, "file": t.filename, "url": t.url} for _id, t in self.added],
            "removed_remotely": self.removed,
            "removals_certain": self.certain,
            "removed_locally": self.removed_locally,
            "only_local": self.only_local,
            "hidden": self.hidden,
        }


def compare(store: PlaylistStore, remote: str, playlist: str) -> Comparison:
    """
    Compare `playlist` with its copy on `remote`. Changes nothing.

    When the playlist was deleted here or made anew there, the old state proves nothing.

    Raises:
        MusicctlError: If the remote playlist does not exist or cannot be read completely.
    """
    service = REMOTES.get(remote)
    name = store.resolve(playlist)
    exists = store.exists(name)
    base = load_base(store.cfg.state_dir, remote, name)
    fetched = service.fetch(store.cfg, name if exists else playlist, base.id)
    if not exists or base.id != fetched.id:
        base = Base()
    merged = merged_files(store.cfg)
    base = replace(base, tracks={merged.get(f, f): item_id for f, item_id in base.tracks.items()})
    result = Comparison(remote, name, fetched, base, hidden=fetched.hidden)

    local = {e.filename: Path(e.filename) for e in store.load(name)}
    gone = {f: Path(f) for f in base.tracks if f not in local}
    matcher = Matcher(store, service.known_ids(store.cfg))
    for filename, item_id in base.tracks.items():
        matcher.by_id[item_id].add(filename)
    new: dict[str, Candidate] = {}
    for item in fetched.items:
        if here := matcher.among(item, local):
            result.shared.update(dict.fromkeys(here, item.id))
        elif there := matcher.among(item, gone):
            result.removed_locally += sorted(there - set(result.removed_locally))
        else:
            track = matcher.candidate(item)
            if item.id or track.filename:
                new.setdefault(item.id or track.filename, track)
            else:
                result.hidden += 1
    result.added = list(new.items())
    missing = [f for f in local if f not in result.shared]
    result.removed = [f for f in missing if f in base.tracks]
    result.only_local = [f for f in missing if f not in base.tracks]
    return result


def remote_tracks(store: PlaylistStore, remote: str, playlist: str) -> list[Candidate]:
    """The tracks of a remote playlist, in order; those not in the library have no `filename`."""
    service = REMOTES.get(remote)
    name = store.resolve(playlist)
    base = load_base(store.cfg.state_dir, remote, name)
    fetched = service.fetch(store.cfg, name if store.exists(name) else playlist, base.id)
    matcher = Matcher(store, service.known_ids(store.cfg))
    return [matcher.candidate(item) for item in fetched.items if item.title]


def apply(
    store: PlaylistStore,
    changes: Comparison,
    remove: bool,
    tracker: ProgressTracker,
    changing: Callable[[], AbstractContextManager[object]],
) -> dict[str, Any]:
    """
    Merge `changes` into the local playlist: new tracks are downloaded, pinned and appended;
    tracks removed remotely are dropped only if `remove` is set and the removal is proven.

    The playlist is written once, so that one `undo` takes back the pull. What is still pending (failed
    downloads, removals that were not applied, local removals) is found again the next time.

    Returns:
        `{"added", "removed", "failed", "not_downloaded"}` (filenames, filenames, how many, and which).
    """
    name, tracks = changes.playlist, [t for _id, t in changes.added]
    wanted = Wanted(store, [name])
    entries, refused = localize(store, tracks, False, tracker, playlist=name) if tracks else ([], [])
    with changing():
        wanted.look()
        return _merge(store, changes, remove, still_there(store, entries)) | counted(refused)


def _merge(
    store: PlaylistStore, changes: Comparison, remove: bool, entries: list[PlaylistEntry]
) -> dict[str, Any]:
    """The part of `apply` that changes something, with the playlist as it is now."""
    state_dir, name, base = store.cfg.state_dir, changes.playlist, changes.base
    gone = set(changes.dropped(remove))
    old = store.load(name)
    kept = [e for e in old if e.filename not in gone]
    present = {e.filename for e in kept}
    added: dict[str, PlaylistEntry] = {e.filename: e for e in entries if e.filename not in present}
    if added or gone:
        store.save(name, [*kept, *added.values()])
        for filename in gone:
            unpin_track(state_dir, name, filename)
        pin_tracks(state_dir, name, [(e, "end") for e in added.values()])

    ids = {t.filename: item_id for item_id, t in changes.added if t.filename}
    REMOTES.get(changes.remote).remember(store.cfg, {f: i for f, i in ids.items() if f in added})
    known = present | set(changes.removed_locally)
    shared = {f: i or base.tracks.get(f, "") for f, i in changes.shared.items()}
    seen = {f: i for f, i in base.tracks.items() if f in known} | shared | ids
    hidden = base.hidden if changes.removed and not changes.certain else changes.hidden
    save_base(state_dir, changes.remote, name, Base(changes.fetched.id, seen, hidden))
    return {
        "added": list(added),
        "removed": [e.filename for e in old if e.filename in gone],
    }
