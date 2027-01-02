"""Taking back the last change of a playlist."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..app import App
from ..core.manifest import set_pins
from ..core.merged import merged_files, repoint, repoint_pins
from ..core.snapshots import Snapshots
from ..errors import UsageError
from ..platform.reading import read_text
from .days import bring_back
from .playlist_covers import bring_back as bring_cover_back
from .playlists import free_name, rename


@dataclass(frozen=True)
class Undone:
    """What was restored.

    Attributes:
        renamed_from: The name it had, when the last change was a new name.
        removed: The last change had created the playlist.
        songs: Files that came back from the trash with it.
    """

    playlist: str
    tracks: int
    renamed_from: str = ""
    removed: bool = False
    songs: tuple[str, ...] = ()


def _last(snaps: Snapshots, name: str) -> Path:
    available = snaps.list(name)
    if not available:
        raise UsageError(f"No snapshot of '{name}' to restore.")
    return available[-1]


def _check(app: App, snaps: Snapshots, names: Sequence[str]) -> None:
    """Raises `UsageError` unless the last change of each of `names` can be taken back beside the others."""
    after: dict[str, str] = {}
    for name in names:
        renamed = snaps.renamed(_last(snaps, name))
        previous = free_name(app.store, renamed[0], renaming=name) if renamed else name
        if other := after.get(previous.casefold()):
            raise UsageError(f"'{other}' and '{name}' would both be called '{previous}'. Undo one of them.")
        after[previous.casefold()] = name


def undo_all(app: App, snaps: Snapshots, names: Sequence[str], dry_run: bool = False) -> list[Undone]:
    """
    `undo_last` for each of `names`.

    Raises:
        UsageError: If one cannot be restored (then none is).
    """
    _check(app, snaps, names)
    return [undo_last(app, snaps, name, dry_run) for name in names]


def undo_last(app: App, snaps: Snapshots, name: str, dry_run: bool = False) -> Undone:
    """
    Restore `name` to before its last change; players are left for the caller to refresh.

    Raises:
        UsageError: If there is nothing to restore.
    """
    snapshot = _last(snaps, name)
    if renamed := snaps.renamed(snapshot):
        previous, leave = renamed
        rename(app, name, previous, dry_run, leave)
        if not dry_run:
            _drop_rename(snaps, previous)
        return Undone(previous, len(app.store.load(name if dry_run else previous)), renamed_from=name)
    return _restore(app, snaps, name, snapshot, dry_run)


def _drop_rename(snaps: Snapshots, name: str) -> None:
    """The snapshot of the rename that was taken back: `name` was called so before it. It may have another time now."""
    of_renames = (
        path for path in reversed(snaps.list(name)) if (told := snaps.renamed(path)) and told[0] == name
    )
    if path := next(of_renames, None):
        snaps.drop(path)


def _restore(app: App, snaps: Snapshots, name: str, snapshot: Path, dry_run: bool) -> Undone:
    """An empty `snapshot` says that the last change created the playlist, which is deleted."""
    text, pins = read_text(snapshot), snaps.pins(snapshot)
    merged = merged_files(app.cfg)
    entries = repoint(app.store.from_here(app.store.codec.loads(text)), merged)
    back = bring_back(app.cfg, name, (e.filename for e in entries), dry_run)
    if text:
        bring_cover_back(app.store, snaps, name, dry_run)
        app.store.save(name, entries, dry_run=dry_run)
    else:
        app.store.delete(name, dry_run=dry_run)
        app.remove_from_players(name, dry_run)
    if not dry_run:
        if pins is not None:
            set_pins(app.cfg.state_dir, name, repoint_pins(pins, merged))
        snaps.drop(snapshot)
    return Undone(name, len(entries), removed=not text, songs=tuple(back))
