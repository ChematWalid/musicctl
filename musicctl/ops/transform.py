"""Whole-playlist transformations: merge, dedupe, slice, shuffle, diff."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ..core.manifest import pin_tracks
from ..core.models import PlaylistEntry
from ..core.positions import parse_range, resolve_insert_index
from ..core.store import PlaylistStore
from .duplicates import DuplicatePolicy, PolicyResolver, keep_policy

SortKey = Literal["", "artist", "title", "duration"]


def insert_entries(
    store: PlaylistStore,
    dest: str,
    incoming: list[PlaylistEntry],
    position: str | int = "end",
    dup_mode: DuplicatePolicy = "ask",
    pin: bool = True,
    dry_run: bool = False,
    resolver: PolicyResolver = keep_policy,
) -> dict[str, int]:
    """
    Insert `incoming` (in order) into `dest` at `position`, applying the duplicate policy.

    Returns:
        `{"added", "skipped", "total"}` counts.
    """
    dest_name = store.resolve(dest)
    dest_entries = store.load(dest_name)
    existing = {e.filename for e in dest_entries}
    policy = resolver(dup_mode, sum(1 for e in incoming if e.filename in existing), dest_name)

    to_insert: list[PlaylistEntry] = []
    placed: set[str] = set()
    skipped = 0
    for e in incoming:
        if e.filename in existing:
            if policy == "skip" or (policy == "move" and e.filename in placed):
                skipped += 1
                continue
            if policy == "move":
                dest_entries = [d for d in dest_entries if d.filename != e.filename]
        to_insert.append(e)
        existing.add(e.filename)
        placed.add(e.filename)

    idx = resolve_insert_index(position, len(dest_entries))
    # Sync re-inserts pins one by one, so a block at a fixed index needs consecutive positions.
    fixed = resolve_insert_index(position, len(dest_entries) + 1) == idx
    dest_entries[idx:idx] = to_insert
    store.save(dest_name, dest_entries, dry_run=dry_run)
    if pin and not dry_run:
        pins = [(e, idx + 1 + i if fixed and i else position) for i, e in enumerate(to_insert)]
        pin_tracks(store.cfg.state_dir, dest_name, pins)
    return {"added": len(to_insert), "skipped": skipped, "total": len(dest_entries)}


def merge(
    store: PlaylistStore,
    sources: Sequence[str],
    dest: str,
    position: str | int = "end",
    dup_mode: DuplicatePolicy = "ask",
    pin: bool = True,
    dry_run: bool = False,
    resolver: PolicyResolver = keep_policy,
) -> dict[str, int]:
    """Insert every track of `sources` (in order) into `dest`; see `insert_entries`."""
    incoming: list[PlaylistEntry] = []
    for src in sources:
        incoming.extend(store.load_required(store.resolve(src), what="Source playlist"))
    return insert_entries(store, dest, incoming, position, dup_mode, pin, dry_run, resolver)


def dedupe(
    store: PlaylistStore, playlist: str, keep: Literal["first", "last"] = "first", dry_run: bool = False
) -> dict[str, int]:
    """Drop repeated tracks, keeping the first or last occurrence. Returns before/after/removed."""
    name = store.resolve(playlist)
    entries = store.load_required(name)
    seen: set[str] = set()
    cleaned: list[PlaylistEntry] = []
    for e in entries if keep == "first" else reversed(entries):
        if e.filename not in seen:
            seen.add(e.filename)
            cleaned.append(e)
    if keep != "first":
        cleaned.reverse()

    removed = len(entries) - len(cleaned)
    if removed > 0:
        store.save(name, cleaned, dry_run=dry_run)
    return {"before": len(entries), "after": len(cleaned), "removed": removed}


@dataclass(frozen=True)
class SliceSpec:
    """Filters applied in order: range, exclude, artist, match, sort, reverse, random sample."""

    range_spec: str = ""
    random_n: int = 0
    artist: str = ""
    match: str = ""
    exclude: tuple[str, ...] = ()
    sort_by: SortKey = ""
    reverse: bool = False


def _title_of(entry: PlaylistEntry) -> str:
    return (entry.label.split(" - ", 1)[1] if " - " in entry.label else entry.label).casefold()


def select(store: PlaylistStore, entries: list[PlaylistEntry], spec: SliceSpec) -> list[PlaylistEntry]:
    """Apply `spec` to `entries` and return the selected entries (input is not modified)."""
    result = list(entries)
    if spec.range_spec:
        start, end = parse_range(spec.range_spec, len(result))
        result = result[start:end]
    if spec.exclude:
        excluded: set[str] = set()
        for other in spec.exclude:
            excluded.update(e.filename for e in store.load(store.resolve(other)))
        result = [e for e in result if e.filename not in excluded]
    if spec.artist:
        needle = spec.artist.casefold()
        result = [e for e in result if needle in e.label.split(" - ", 1)[0].casefold()]
    if spec.match:
        needle = spec.match.casefold()
        result = [e for e in result if needle in e.label.casefold() or needle in e.filename.casefold()]
    if spec.sort_by == "artist":
        result.sort(key=lambda e: e.label.casefold())
    elif spec.sort_by == "title":
        result.sort(key=_title_of)
    elif spec.sort_by == "duration":
        result.sort(key=lambda e: e.duration)
    if spec.reverse:
        result.reverse()
    if spec.random_n > 0 and len(result) > spec.random_n:
        result = random.sample(result, spec.random_n)
    return result


def slice_into(
    store: PlaylistStore, source: str, dest: str, spec: SliceSpec, pin: bool = True, dry_run: bool = False
) -> dict[str, int]:
    """Create/overwrite `dest` with the tracks of `source` selected by `spec`."""
    entries = store.load_required(store.resolve(source), what="Source playlist")
    selected = select(store, entries, spec)
    dest_name = store.resolve(dest)
    store.save(dest_name, selected, dry_run=dry_run)
    if pin and not dry_run:
        pin_tracks(store.cfg.state_dir, dest_name, [(e, "end") for e in selected])
    return {"tracks": len(selected)}


def shuffle(store: PlaylistStore, playlist: str, dest: str = "", dry_run: bool = False) -> dict[str, int]:
    """Shuffle `playlist` in place, or write the shuffled order to `dest`."""
    src_name = store.resolve(playlist)
    entries = store.load_required(src_name)
    random.shuffle(entries)
    store.save(store.resolve(dest or src_name), entries, dry_run=dry_run)
    return {"tracks": len(entries)}


def diff(store: PlaylistStore, first: str, second: str) -> dict[str, list[str]]:
    """Filenames shared by both playlists and unique to each, in playlist order."""
    f1 = list(dict.fromkeys(e.filename for e in store.load_required(store.resolve(first))))
    f2 = list(dict.fromkeys(e.filename for e in store.load_required(store.resolve(second))))
    set1, set2 = set(f1), set(f2)
    return {
        "shared": [f for f in f1 if f in set2],
        "only_first": [f for f in f1 if f not in set2],
        "only_second": [f for f in f2 if f not in set1],
    }
