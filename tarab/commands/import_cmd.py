"""`tarab import`: create or extend playlists from their files, and copy audio files into the library."""

from __future__ import annotations

import argparse
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..download import patient, tell_left
from ..errors import EXIT_PARTIAL, UsageError
from ..formats import FORMATS, TrackRef, format_for_path
from ..formats.base import told_if_odd
from ..ops.importing import ImportOptions, ImportReport, resolve_ref
from ..ops.playlists import Wanted
from ..ops.tracks import still_there
from ..ops.transform import insert_entries
from ..platform.reading import read_text
from ..services import daily_runs
from ..ui.plural import count
from ..ui.prompt import ask_duplicate_policy
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, dup_mode
from .base import CommandSpec, Context, register

log = logging.getLogger("tarab")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `import`."""
    exts = ", ".join(ext for _n, f in FORMATS.items() for ext in f.extensions)
    p.add_argument(
        "files", nargs="+", type=Path, metavar="FILE", help=f"Playlist files: {exts}; or audio files"
    )
    p.add_argument(
        "-p",
        "--playlist",
        "--into",
        default="",
        metavar="NAME",
        help="Target playlist (default: file name; none for audio files)",
    )
    p.add_argument(
        "--replace", action="store_true", help="Replace the playlist's contents instead of adding to it"
    )
    add_position(p, "Insert position when adding to an existing playlist", default="end")
    add_dup_flags(p)
    p.add_argument("--no-download", action="store_true", help="Only use songs already available locally")
    p.add_argument(
        "--yt", action="store_true", help="Force yt-dlp search instead of spotDL for missing songs"
    )
    add_no_pin(p)
    add_no_refresh(p)


def import_file(ctx: Context, path: Path, options: ImportOptions) -> tuple[str, dict[str, Any], ImportReport]:
    """Resolve every track of `path` and write them into the target playlist."""
    if not path.is_file():
        raise UsageError(f"File not found: {path}")
    with told_if_odd(path):
        refs = format_for_path(path).parse(read_text(path).removeprefix("\ufeff"))
    if not refs:
        log.warning("Tarab found no songs in %s.", path.name)
    return _write(ctx, ctx.args.playlist or path.stem, refs, path.parent, options)


def _write(
    ctx: Context, playlist: str, refs: list[TrackRef], base_dir: Path, options: ImportOptions
) -> tuple[str, dict[str, Any], ImportReport]:
    """
    Resolve `refs` and write them into `playlist`; into none, only the library, when it is empty.

    When nothing was found, what is there stays, also with `--replace`.
    """
    report = ImportReport()
    options = replace(options, playlist=playlist)
    tracker = ctx.progress(len(refs))
    entries: list[PlaylistEntry] = []
    wanted = Wanted(ctx.store, [playlist] if playlist else [])
    with patient():
        for idx, ref in enumerate(refs, start=1):
            tracker.update(idx / max(1, len(refs)) * 100.0, detail=ref.label, completed=idx)
            track = resolve_ref(ctx.cfg, ref, base_dir, options, report)
            if track is not None:
                entries.append(ctx.store.entry_for(track))
    tell_left(sum(song["later"] for song in report.failed))
    tracker.finish(detail=f"{len(entries)}/{len(refs)} resolved")
    with ctx.changing():
        wanted.look()
        found = entries if ctx.dry_run else still_there(ctx.store, entries)
        name, counts = _put(ctx, playlist, found, wanted=len(refs))
    return name, counts, report


def _put(
    ctx: Context, playlist: str, entries: list[PlaylistEntry], wanted: int
) -> tuple[str, dict[str, Any]]:
    """Write `entries` into `playlist`, see `_write`. The library is locked."""
    if not playlist:
        if not ctx.dry_run:
            daily_runs.chosen_by_user(ctx.cfg.state_dir, (entry.filename for entry in entries))
        return "", {}
    name = ctx.store.resolve(playlist)
    if not entries and (wanted or ctx.store.exists(name)):
        counts = {"added": 0, "skipped": 0, "total": len(ctx.store.load(name))}
    elif ctx.args.replace:
        ctx.store.save(name, entries, dry_run=ctx.dry_run)
        counts = {"added": len(entries), "skipped": 0, "total": len(entries)}
    else:
        counts = insert_entries(
            ctx.store,
            name,
            entries,
            position=ctx.args.at,
            dup_mode=dup_mode(ctx.args, default="skip"),
            pin=not ctx.args.no_pin,
            dry_run=ctx.dry_run,
            resolver=ask_duplicate_policy,
        )
    return name, counts


def _import_songs(
    ctx: Context, files: list[Path], options: ImportOptions
) -> tuple[dict[str, Any], list[str]]:
    """
    Copy audio files into the library, and into the target playlist if one is named.

    The names are quoted, as locations in playlist files are.
    """
    for path in files:
        if not path.is_file():
            raise UsageError(f"File not found: {path}")
    refs = [TrackRef(location=quote(str(path.absolute()))) for path in files]
    name, counts, report = _write(ctx, ctx.args.playlist, refs, Path(), replace(options, named_by_user=True))
    report.unresolved = [unquote(label) for label in report.unresolved]
    lines = [
        f"{count(len(files), 'audio file')}: copied {report.copied}, "
        f"in library {report.in_library}, not copied {len(report.unresolved)}"
        + (f" -> {name}: added {counts['added']}, skipped {counts['skipped']}" if name else "")
    ]
    lines += [f"  ? {label}" for label in report.unresolved]
    return {"playlist": name or None, **counts, **vars(report)}, lines


def run(ctx: Context) -> int:
    """
    Execute `import`. Returns 1 when some tracks could not be resolved.

    Audio files come first: a playlist among the files may name them.
    """
    options = ImportOptions(download=not ctx.args.no_download, force_yt=ctx.args.yt, dry_run=ctx.dry_run)
    results: list[dict[str, Any]] = []
    lines: list[str] = []
    files = [path.expanduser() for path in ctx.args.files]
    audio = [path for path in files if path.suffix.lower() in AUDIO_EXTENSIONS]
    songs: dict[str, Any] | None = None
    if audio:
        songs, lines = _import_songs(ctx, audio, options)
    for path in [path for path in files if path not in audio]:
        name, counts, report = import_file(ctx, path, options)
        results.append({"file": str(path), "playlist": name, **counts, **vars(report)})
        lines.append(
            f"{path.name} -> {name}: added {counts['added']}, skipped {counts['skipped']} "
            f"(in library {report.in_library}, copied {report.copied}, downloaded {report.downloaded}, "
            f"unresolved {len(report.unresolved)})"
        )
        lines += [f"  ? {label}" for label in report.unresolved]
    done = [*results, songs] if songs else results
    if ctx.args.replace or dup_mode(ctx.args, default="skip") == "skip":
        ctx.out.needs = next((r["needs"] for r in done if r["needs"]), "")
    with ctx.changing():
        ctx.refresh([r["playlist"] for r in done if r["playlist"]])
    ctx.out.emit({"imports": results, "songs": songs}, "\n".join(lines))
    return EXIT_PARTIAL if any(r["unresolved"] for r in done) else 0


COMMAND = register(
    CommandSpec(
        "import",
        "Import playlist files (M3U, PLS, XSPF, JSPF, CSV), or copy audio files into the library",
        configure,
        run,
        locks_itself=True,
        title=lambda args: f"Import {', '.join(f.name for f in args.files)}",
        kind="task",
    )
)
