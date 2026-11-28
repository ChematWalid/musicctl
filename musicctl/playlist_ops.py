"""Playlist folder, M3U8, MPD, and cliamp operations."""

from __future__ import annotations

import logging
import os
import random
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .config import MusicConfig
from .downloader import TrackResult, sanitize_filename
from .manifest import pin_track, unpin_track

log = logging.getLogger("musicctl")


@dataclass
class M3UEntry:
    """Single entry in an M3U/M3U8 playlist."""

    duration: int
    label: str
    path_str: str

    @property
    def filename(self) -> str:
        return Path(self.path_str).name


def resolve_playlist_name(playlists_dir: Path, raw_name: str) -> str:
    """Resolve an existing playlist name case-insensitively, or sanitize a new name."""
    safe = sanitize_filename(raw_name, "Unnamed Playlist")
    if (playlists_dir / f"{safe}.m3u8").is_file():
        return safe
    if playlists_dir.is_dir():
        target_cf = safe.casefold()
        for p in playlists_dir.glob("*.m3u8"):
            if p.stem.casefold() == target_cf:
                return p.stem
    return safe


def parse_m3u8(m3u_path: Path) -> list[M3UEntry]:
    """Read an existing `.m3u8` file into ordered `M3UEntry` items."""
    if not m3u_path.is_file():
        return []
    lines = m3u_path.read_text(encoding="utf-8").splitlines()
    entries: list[M3UEntry] = []
    pending_dur = 0
    pending_label = ""
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("#EXTM3U"):
            continue
        if s.startswith("#EXTINF:"):
            meta = s[len("#EXTINF:") :]
            if "," in meta:
                dur_part, label_part = meta.split(",", 1)
                try:
                    pending_dur = int(float(dur_part.strip()))
                except ValueError:
                    pending_dur = 0
                pending_label = label_part.strip()
            continue
        if s.startswith("#"):
            continue
        label = pending_label or Path(s).stem
        entries.append(M3UEntry(duration=pending_dur, label=label, path_str=s))
        pending_dur = 0
        pending_label = ""
    return entries


def atomic_write_text(path: Path, content: str) -> None:
    """Write `content` to `path` via a temp file + rename so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def write_m3u(m3u_path: Path, entries: list[M3UEntry], dry_run: bool = False) -> None:
    lines = ["#EXTM3U"]
    for e in entries:
        lines.append(f"#EXTINF:{e.duration},{e.label}")
        lines.append(e.path_str)
    if dry_run:
        return
    atomic_write_text(m3u_path, "\n".join(lines) + "\n")


def ensure_link(src: Path, dst: Path, link_mode: str, dry_run: bool = False) -> None:
    if link_mode not in ("hardlink", "symlink") or dry_run:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if link_mode == "hardlink" and not dst.is_symlink():
            if dst.stat().st_ino == src.stat().st_ino:
                return
        elif link_mode == "symlink" and dst.is_symlink():
            if os.readlink(dst) == os.path.relpath(src, dst.parent):
                return
        dst.unlink()

    if link_mode == "hardlink":
        try:
            os.link(src, dst)
        except OSError:
            os.symlink(os.path.relpath(src, dst.parent), dst)
    else:
        os.symlink(os.path.relpath(src, dst.parent), dst)


def resolve_insert_index(position: str | int, length: int) -> int:
    """Convert `start`, `end`, or 1-based index into a 0-based Python list index."""
    if isinstance(position, int):
        if position <= 1:
            return 0
        return min(position - 1, length)

    pos = str(position).strip().lower()
    if pos in ("start", "top", "first", "begin", "beginning", "0"):
        return 0
    if pos in ("end", "bottom", "last", ""):
        return length
    try:
        idx = int(pos)
        if idx < 0:
            return max(0, length + idx + 1)
        if idx <= 1:
            return 0
        return min(idx - 1, length)
    except ValueError as exc:
        raise ValueError(f"Invalid position '{position}'. Use 'start', 'end', or a 1-based index.") from exc


def sync_mpd_m3u(cfg: MusicConfig, safe_name: str, entries: list[M3UEntry], dry_run: bool = False) -> None:
    if not cfg.mpd_playlists_dir:
        return
    mpd_entries = [
        M3UEntry(
            duration=e.duration,
            label=e.label,
            path_str=os.path.relpath(cfg.tracks_dir / e.filename, cfg.tracks_dir),
        )
        for e in entries
    ]
    write_m3u(cfg.mpd_playlists_dir / f"{safe_name}.m3u", mpd_entries, dry_run=dry_run)


def add_track_to_playlist(
    cfg: MusicConfig,
    playlist_name: str,
    track: TrackResult,
    position: str | int = "end",
    on_duplicate: str = "skip",
    pin: bool = True,
    dry_run: bool = False,
) -> tuple[str, int]:
    """
    Insert `track` into `playlist_name` at `position`.

    Returns `(status, 1_based_position)` where status is `'added'`, `'moved'`, or `'skipped'`.
    """
    safe_name = resolve_playlist_name(cfg.playlists_dir, playlist_name)
    m3u8_path = cfg.playlists_dir / f"{safe_name}.m3u8"
    pl_dir = cfg.playlists_dir / safe_name

    entries = parse_m3u8(m3u8_path)
    existing_idx = next((i for i, e in enumerate(entries) if e.filename == track.path.name), None)

    if existing_idx is not None:
        if on_duplicate == "skip":
            return ("skipped", existing_idx + 1)
        if on_duplicate == "move":
            entries.pop(existing_idx)

    rel_from_playlists = os.path.relpath(track.path, cfg.playlists_dir)
    new_entry = M3UEntry(
        duration=track.duration,
        label=track.label,
        path_str=rel_from_playlists,
    )
    insert_at = resolve_insert_index(position, len(entries))
    entries.insert(insert_at, new_entry)

    ensure_link(track.path, pl_dir / track.path.name, cfg.link_mode, dry_run=dry_run)
    write_m3u(m3u8_path, entries, dry_run=dry_run)
    sync_mpd_m3u(cfg, safe_name, entries, dry_run=dry_run)

    if pin and not dry_run:
        pin_track(
            cfg.state_dir,
            safe_name,
            track.path.name,
            track.label,
            track.duration,
            position=position,
        )

    status = "moved" if (existing_idx is not None and on_duplicate == "move") else "added"
    return (status, insert_at + 1)


def remove_track_from_playlist(
    cfg: MusicConfig,
    playlist_name: str,
    target: str,
    dry_run: bool = False,
) -> list[str]:
    """Remove track(s) matching 1-based index or substring from a playlist."""
    safe_name = resolve_playlist_name(cfg.playlists_dir, playlist_name)
    m3u8_path = cfg.playlists_dir / f"{safe_name}.m3u8"
    pl_dir = cfg.playlists_dir / safe_name
    entries = parse_m3u8(m3u8_path)
    if not entries:
        return []

    removed_names: list[str] = []
    if target.isdigit():
        idx = int(target) - 1
        if 0 <= idx < len(entries):
            removed_names.append(entries[idx].filename)
            entries.pop(idx)
    else:
        needle = target.casefold()
        kept: list[M3UEntry] = []
        for e in entries:
            if needle in e.filename.casefold() or needle in e.label.casefold():
                removed_names.append(e.filename)
            else:
                kept.append(e)
        entries = kept

    if not removed_names or dry_run:
        return removed_names

    remaining_files = {e.filename for e in entries}
    for fname in removed_names:
        if fname not in remaining_files:
            link = pl_dir / fname
            if link.exists() or link.is_symlink():
                link.unlink()
            unpin_track(cfg.state_dir, safe_name, fname)

    write_m3u(m3u8_path, entries, dry_run=False)
    sync_mpd_m3u(cfg, safe_name, entries, dry_run=False)
    return removed_names


def refresh_players(
    cfg: MusicConfig,
    playlist_names: list[str],
    refresh_cliamp: bool = True,
    refresh_rmpc: bool = True,
    dry_run: bool = False,
) -> dict[str, bool]:
    """Refresh cliamp imported playlists and trigger MPD/rmpc database update."""
    results = {"cliamp": False, "rmpc": False}
    if dry_run:
        return results

    if refresh_cliamp:
        cliamp_bin = shutil.which("cliamp")
        if cliamp_bin:
            ok = True
            for raw_name in dict.fromkeys(playlist_names):
                safe_name = resolve_playlist_name(cfg.playlists_dir, raw_name)
                m3u8 = cfg.playlists_dir / f"{safe_name}.m3u8"
                if not m3u8.is_file():
                    continue
                subprocess.run(
                    [cliamp_bin, "playlist", "delete", safe_name],
                    capture_output=True,
                    check=False,
                )
                proc = subprocess.run(
                    [cliamp_bin, "playlist", "import", str(m3u8)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode != 0:
                    ok = False
                    log.warning("cliamp import failed for %s: %s", safe_name, proc.stderr.strip())
            results["cliamp"] = ok

    if refresh_rmpc and cfg.mpd_playlists_dir:
        rmpc_bin = shutil.which("rmpc")
        if rmpc_bin:
            rmpc_proc = subprocess.run([rmpc_bin, "update"], capture_output=True, text=True, check=False)
            results["rmpc"] = rmpc_proc.returncode == 0
            if rmpc_proc.returncode != 0:
                log.warning("rmpc update failed: %s", rmpc_proc.stderr.strip())

    return results


def resolve_duplicate_policy(policy: str, dup_count: int, target_desc: str) -> str:
    """Resolve `'ask'` interactively when duplicates exist, else return `'skip'`/`'allow'`/`'move'`."""
    if dup_count <= 0 or policy != "ask":
        return policy
    if not sys.stdin.isatty():
        return "skip"
    ans = (
        input(f"Found {dup_count} duplicate(s) already in '{target_desc}'. [s]kip / [k]eep / [c]ancel? ")
        .strip()
        .lower()
    )
    if ans.startswith("k"):
        return "allow"
    if ans.startswith("c"):
        raise InterruptedError("Cancelled by user.")
    return "skip"


def sync_playlist_artifacts(
    cfg: MusicConfig,
    safe_name: str,
    entries: list[M3UEntry],
    dry_run: bool = False,
) -> None:
    """Sync playlist folder hardlinks/symlinks, `.m3u8`, and MPD `.m3u` to match `entries`."""
    m3u8_path = cfg.playlists_dir / f"{safe_name}.m3u8"
    pl_dir = cfg.playlists_dir / safe_name

    if not dry_run:
        desired = {e.filename for e in entries}
        if cfg.link_mode in ("hardlink", "symlink"):
            pl_dir.mkdir(parents=True, exist_ok=True)
            for fname in desired:
                src = cfg.tracks_dir / fname
                if src.is_file():
                    ensure_link(src, pl_dir / fname, cfg.link_mode, dry_run=False)
            for existing in pl_dir.iterdir():
                if (existing.is_file() or existing.is_symlink()) and existing.name not in desired:
                    existing.unlink()

    write_m3u(m3u8_path, entries, dry_run=dry_run)
    sync_mpd_m3u(cfg, safe_name, entries, dry_run=dry_run)


def merge_playlists(
    cfg: MusicConfig,
    src_names: Sequence[str],
    dest_name: str,
    position: str | int = "end",
    dup_mode: str = "ask",
    pin: bool = True,
    dry_run: bool = False,
) -> dict[str, int]:
    """Insert all tracks from `src_names` into `dest_name` at `position`."""
    safe_dest = resolve_playlist_name(cfg.playlists_dir, dest_name)
    dest_entries = parse_m3u8(cfg.playlists_dir / f"{safe_dest}.m3u8")
    existing_files = {e.filename for e in dest_entries}

    incoming: list[M3UEntry] = []
    for raw_src in src_names:
        safe_src = resolve_playlist_name(cfg.playlists_dir, raw_src)
        src_m3u8 = cfg.playlists_dir / f"{safe_src}.m3u8"
        if not src_m3u8.is_file():
            raise FileNotFoundError(f"Source playlist not found: {src_m3u8}")
        incoming.extend(parse_m3u8(src_m3u8))

    dups = sum(1 for e in incoming if e.filename in existing_files)
    policy = resolve_duplicate_policy(dup_mode, dups, safe_dest)

    to_insert: list[M3UEntry] = []
    skipped = 0
    for e in incoming:
        if e.filename in existing_files:
            if policy == "skip":
                skipped += 1
                continue
            if policy == "move":
                dest_entries = [d for d in dest_entries if d.filename != e.filename]
        to_insert.append(e)
        existing_files.add(e.filename)

    idx = resolve_insert_index(position, len(dest_entries))
    dest_entries[idx:idx] = to_insert
    sync_playlist_artifacts(cfg, safe_dest, dest_entries, dry_run=dry_run)

    if pin and not dry_run:
        for e in to_insert:
            pin_track(cfg.state_dir, safe_dest, e.filename, e.label, e.duration, position=position)

    return {"added": len(to_insert), "skipped": skipped, "total": len(dest_entries)}


def dedupe_playlist(
    cfg: MusicConfig,
    playlist_name: str,
    keep: str = "first",
    dry_run: bool = False,
) -> dict[str, int]:
    """Remove duplicate tracks from `playlist_name`, keeping `'first'` or `'last'`."""
    safe_name = resolve_playlist_name(cfg.playlists_dir, playlist_name)
    m3u8_path = cfg.playlists_dir / f"{safe_name}.m3u8"
    if not m3u8_path.is_file():
        raise FileNotFoundError(f"Playlist not found: {m3u8_path}")

    entries = parse_m3u8(m3u8_path)
    seen: set[str] = set()
    cleaned: list[M3UEntry] = []

    iterable = entries if keep == "first" else reversed(entries)
    for e in iterable:
        if e.filename not in seen:
            seen.add(e.filename)
            cleaned.append(e)
    if keep != "first":
        cleaned.reverse()

    removed = len(entries) - len(cleaned)
    if removed > 0:
        sync_playlist_artifacts(cfg, safe_name, cleaned, dry_run=dry_run)
    return {"before": len(entries), "after": len(cleaned), "removed": removed}


def _parse_range(range_spec: str, length: int) -> tuple[int, int]:
    parts = range_spec.split(":", 1)
    if len(parts) != 2:
        raise ValueError(f"Invalid range '{range_spec}'. Expected START:END (1-based, e.g. 1:50).")
    start = int(parts[0]) - 1 if parts[0].strip() else 0
    end = int(parts[1]) if parts[1].strip() else length
    return max(0, start), min(length, end)


def slice_playlist(
    cfg: MusicConfig,
    src_name: str,
    dest_name: str,
    range_spec: str = "",
    random_n: int = 0,
    artist_filter: str = "",
    match_filter: str = "",
    exclude_playlists: Sequence[str] = (),
    sort_by: str = "",
    reverse: bool = False,
    pin: bool = True,
    dry_run: bool = False,
) -> dict[str, int]:
    """Create a sub-playlist `dest_name` from `src_name` using filters/slicing."""
    safe_src = resolve_playlist_name(cfg.playlists_dir, src_name)
    src_m3u8 = cfg.playlists_dir / f"{safe_src}.m3u8"
    if not src_m3u8.is_file():
        raise FileNotFoundError(f"Source playlist not found: {src_m3u8}")

    entries = parse_m3u8(src_m3u8)

    if range_spec:
        s, e = _parse_range(range_spec, len(entries))
        entries = entries[s:e]

    if exclude_playlists:
        excluded: set[str] = set()
        for ex in exclude_playlists:
            safe_ex = resolve_playlist_name(cfg.playlists_dir, ex)
            excluded.update(item.filename for item in parse_m3u8(cfg.playlists_dir / f"{safe_ex}.m3u8"))
        entries = [item for item in entries if item.filename not in excluded]

    if artist_filter:
        a_needle = artist_filter.casefold()
        entries = [item for item in entries if a_needle in item.label.split(" - ", 1)[0].casefold()]

    if match_filter:
        m_needle = match_filter.casefold()
        entries = [
            item
            for item in entries
            if m_needle in item.label.casefold() or m_needle in item.filename.casefold()
        ]

    if sort_by:
        key = sort_by.lower()
        if key == "artist":
            entries.sort(key=lambda x: x.label.casefold())
        elif key == "title":
            entries.sort(
                key=lambda x: (x.label.split(" - ", 1)[1] if " - " in x.label else x.label).casefold()
            )
        elif key == "duration":
            entries.sort(key=lambda x: x.duration)

    if reverse:
        entries.reverse()

    if random_n > 0 and len(entries) > random_n:
        entries = random.sample(entries, random_n)

    safe_dest = resolve_playlist_name(cfg.playlists_dir, dest_name)
    sync_playlist_artifacts(cfg, safe_dest, entries, dry_run=dry_run)
    if pin and not dry_run:
        for item in entries:
            pin_track(cfg.state_dir, safe_dest, item.filename, item.label, item.duration, position="end")

    return {"tracks": len(entries)}


def shuffle_playlist(
    cfg: MusicConfig,
    playlist_name: str,
    dest_name: str = "",
    dry_run: bool = False,
) -> dict[str, int]:
    """Shuffle `playlist_name` in-place or into `dest_name`."""
    safe_src = resolve_playlist_name(cfg.playlists_dir, playlist_name)
    src_m3u8 = cfg.playlists_dir / f"{safe_src}.m3u8"
    if not src_m3u8.is_file():
        raise FileNotFoundError(f"Playlist not found: {src_m3u8}")

    entries = parse_m3u8(src_m3u8)
    random.shuffle(entries)
    safe_dest = resolve_playlist_name(cfg.playlists_dir, dest_name or safe_src)
    sync_playlist_artifacts(cfg, safe_dest, entries, dry_run=dry_run)
    return {"tracks": len(entries)}


def diff_playlists(cfg: MusicConfig, pl1_name: str, pl2_name: str) -> dict[str, list[str]]:
    """Return shared, only_in_1, and only_in_2 filenames between two playlists."""
    s1 = resolve_playlist_name(cfg.playlists_dir, pl1_name)
    s2 = resolve_playlist_name(cfg.playlists_dir, pl2_name)
    p1 = cfg.playlists_dir / f"{s1}.m3u8"
    p2 = cfg.playlists_dir / f"{s2}.m3u8"
    if not p1.is_file():
        raise FileNotFoundError(f"Playlist not found: {p1}")
    if not p2.is_file():
        raise FileNotFoundError(f"Playlist not found: {p2}")

    f1 = list(dict.fromkeys(e.filename for e in parse_m3u8(p1)))
    f2 = list(dict.fromkeys(e.filename for e in parse_m3u8(p2)))
    set1, set2 = set(f1), set(f2)

    return {
        "shared": [f for f in f1 if f in set2],
        "only_first": [f for f in f1 if f not in set2],
        "only_second": [f for f in f2 if f not in set1],
    }
