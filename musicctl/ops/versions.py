"""Earlier versions of a playlist, and going back to one."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from ..app import App
from ..core.manifest import set_pins
from ..core.merged import merged_files, repoint, repoint_pins
from ..core.models import PlaylistEntry
from ..core.snapshots import STAMP, Snapshots
from ..errors import UsageError
from ..platform.reading import read_text
from ..ui.plural import count
from .days import bring_back


@dataclass(frozen=True)
class Version:
    """
    How a playlist was until one of its changes.

    Attributes:
        id: Names it for `go_back`.
        until: When that change was made, ISO 8601.
        tracks: How many songs it had.
        change: What that change did, in words.
    """

    id: str
    until: str
    tracks: int
    change: str


def versions(app: App, snaps: Snapshots, name: str) -> list[Version]:
    """The versions of the playlist `name` that are kept, the newest first."""
    kept = snaps.list(name)
    texts = [read_text(path) for path in kept]
    states = [app.store.codec.loads(text) if text else None for text in texts]
    states.append(app.store.load(name) if app.store.exists(name) else None)
    found = []
    for path, (before, after) in zip(kept, pairwise(states), strict=True):
        if before is None:  # it did not exist yet: that is none to go back to
            continue
        renamed = snaps.renamed(path)
        change = f"renamed, was {renamed[0]}" if renamed else _change(before, after)
        found.append(Version(path.stem, _moment(path), len(before), change))
    return found[::-1]


def _moment(snapshot: Path) -> str:
    return datetime.strptime(snapshot.stem, STAMP).replace(tzinfo=UTC).astimezone().isoformat()


def _change(before: Sequence[PlaylistEntry], after: Sequence[PlaylistEntry] | None) -> str:
    """What was done to `before`, in a few words."""
    if after is None:
        return "deleted"
    had, has = Counter(e.filename for e in before), Counter(e.filename for e in after)
    added, removed = (has - had).total(), (had - has).total()
    parts = [f"{count(added, 'song')} added"] * bool(added) + [f"{count(removed, 'song')} removed"] * bool(
        removed
    )
    if parts:
        return ", ".join(parts)
    return (
        "order changed" if [e.filename for e in before] != [e.filename for e in after] else "details changed"
    )


def go_back(
    app: App, snaps: Snapshots, name: str, version: str, dry_run: bool = False
) -> tuple[int, list[str]]:
    """
    Make the playlist `name` what it was in `version`.

    Its present songs become a version themselves, so this can be undone. Players are left for the caller.

    Returns:
        `(how many songs it has then, files that came back from the trash)`.

    Raises:
        UsageError: If there is no such version.
    """
    snapshot = next((path for path in snaps.list(name) if path.stem == version), None)
    text = read_text(snapshot) if snapshot else ""
    if snapshot is None or not text:
        raise UsageError(f"'{name}' has no version {version!r}; `musicctl undo {name!r} --list` shows them.")
    merged, pins = merged_files(app.cfg), snaps.pins(snapshot)
    entries = repoint(app.store.from_here(app.store.codec.loads(text)), merged)
    back = bring_back(app.cfg, name, (e.filename for e in entries), dry_run)
    app.store.save(name, entries, dry_run=dry_run)
    if pins is not None and not dry_run:
        set_pins(app.cfg.state_dir, name, repoint_pins(pins, merged))
    return len(entries), back
