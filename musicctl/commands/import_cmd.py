"""`musicctl import`: create or extend playlists from M3U/PLS/XSPF/JSPF/CSV files."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from ..core.models import PlaylistEntry
from ..errors import EXIT_PARTIAL, UsageError
from ..formats import FORMATS, format_for_path
from ..ops.importing import ImportOptions, ImportReport, resolve_ref
from ..ops.transform import insert_entries
from ..ui.prompt import ask_duplicate_policy
from .args import add_dup_flags, add_no_pin, add_no_refresh, add_position, dup_mode
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `import`."""
    exts = ", ".join(ext for _n, f in FORMATS.items() for ext in f.extensions)
    p.add_argument("files", nargs="+", type=Path, metavar="FILE", help=f"Playlist file(s): {exts}")
    p.add_argument(
        "-p", "--playlist", "--into", default="", metavar="NAME", help="Target playlist (default: file name)"
    )
    p.add_argument(
        "--replace", action="store_true", help="Replace the playlist's contents instead of adding to it"
    )
    add_position(p, "Insert position when adding to an existing playlist")
    add_dup_flags(p)
    p.add_argument("--no-download", action="store_true", help="Only use tracks already available locally")
    p.add_argument(
        "--yt", action="store_true", help="Force yt-dlp search instead of spotDL for missing tracks"
    )
    add_no_pin(p)
    add_no_refresh(p)


def import_file(ctx: Context, path: Path, options: ImportOptions) -> tuple[str, dict[str, Any], ImportReport]:
    """Resolve every track of `path` and write them into the target playlist."""
    if not path.is_file():
        raise UsageError(f"File not found: {path}")
    refs = format_for_path(path).parse(path.read_text(encoding="utf-8-sig"))
    report = ImportReport()
    tracker = ctx.progress(len(refs))
    entries: list[PlaylistEntry] = []
    for idx, ref in enumerate(refs, start=1):
        tracker.update(idx / max(1, len(refs)) * 100.0, detail=ref.label, completed=idx)
        track = resolve_ref(ctx.cfg, ref, path.parent, options, report)
        if track is not None:
            entries.append(ctx.store.entry_for(track))
    tracker.finish(detail=f"{len(entries)}/{len(refs)} resolved")

    name = ctx.store.resolve(ctx.args.playlist or path.stem)
    if refs and not entries:  # nothing resolved: keep what is there, also with --replace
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
    return name, counts, report


def run(ctx: Context) -> int:
    """Execute `import`. Returns 1 when some tracks could not be resolved."""
    options = ImportOptions(download=not ctx.args.no_download, force_yt=ctx.args.yt, dry_run=ctx.dry_run)
    results: list[dict[str, Any]] = []
    lines: list[str] = []
    for path in ctx.args.files:
        name, counts, report = import_file(ctx, path.expanduser(), options)
        results.append({"file": str(path), "playlist": name, **counts, **vars(report)})
        lines.append(
            f"{path.name} -> {name}: added {counts['added']}, skipped {counts['skipped']} "
            f"(in library {report.in_library}, copied {report.copied}, downloaded {report.downloaded}, "
            f"unresolved {len(report.unresolved)})"
        )
        lines += [f"  ? {label}" for label in report.unresolved]
    ctx.refresh([r["playlist"] for r in results])
    ctx.out.emit({"imports": results}, "\n".join(lines))
    return EXIT_PARTIAL if any(r["unresolved"] for r in results) else 0


COMMAND = register(
    CommandSpec(
        "import",
        "Import playlist files (M3U, PLS, XSPF, JSPF, CSV)",
        configure,
        run,
        title=lambda args: f"Import {', '.join(f.name for f in args.files)}",
    )
)
