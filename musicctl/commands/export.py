"""`musicctl export`: write playlists as M3U/PLS/XSPF/JSPF/CSV for other players and apps."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..errors import UsageError
from ..formats import FORMATS, PlaylistFormat, format_for_path
from ..ops.exporting import export_tracks
from ..ui.plural import count
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `export`."""
    p.add_argument("playlists", nargs="*", metavar="NAME", help="Playlists to export")
    p.add_argument("--all", action="store_true", help="Export every playlist")
    p.add_argument(
        "-f", "--format", choices=FORMATS.names(), help="Output format (default: from -o suffix, else m3u8)"
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("."),
        help="Output file, directory, or '-' for stdout (default: .)",
    )
    p.add_argument(
        "--absolute", action="store_true", help="Write absolute paths (default: relative to the output file)"
    )


def _choose_format(args: argparse.Namespace) -> PlaylistFormat:
    if args.format:
        return FORMATS.get(args.format)
    if args.output.suffix and str(args.output) != "-":
        return format_for_path(args.output)
    return FORMATS.get("m3u8")


def _target(args: argparse.Namespace, name: str, fmt: PlaylistFormat, single: bool) -> Path | None:
    """Output path for `name` (None means stdout)."""
    if str(args.output) == "-":
        return None
    if single and args.output.suffix:
        return Path(args.output).expanduser().resolve()
    return (Path(args.output).expanduser() / f"{name}{fmt.extensions[0]}").resolve()


def run(ctx: Context) -> int:
    """Execute `export`."""
    args = ctx.args
    names = ctx.store.names() if args.all else [ctx.store.resolve(n) for n in args.playlists]
    if not names:
        raise UsageError("Name the playlists to export, or pass --all.")
    if str(args.output) == "-" and len(names) > 1:
        raise UsageError("Exporting to stdout ('-o -') supports a single playlist.")
    fmt = _choose_format(args)
    written: list[dict[str, str | int]] = []
    for name in names:
        target = _target(args, name, fmt, single=len(names) == 1)
        relative_to = None if args.absolute else (target.parent if target else Path.cwd())
        tracks = export_tracks(ctx.store, name, relative_to)
        content = fmt.render(name, tracks)
        if target is None:
            ctx.out.emit_text({"format": fmt.name, "playlist": name, "text": content}, content)
            return 0
        if not ctx.dry_run:
            atomic_write_text(target, content)
        written.append({"playlist": name, "file": str(target), "tracks": len(tracks)})
    ctx.out.emit(
        {"format": fmt.name, "exports": written},
        "\n".join(f"{w['playlist']} -> {w['file']} ({count(int(w['tracks']), 'song')})" for w in written),
    )
    return 0


COMMAND = register(
    CommandSpec(
        "export",
        "Export playlists to M3U, PLS, XSPF, JSPF or CSV files",
        configure,
        run,
        mutates=False,
        title=lambda args: (
            "" if str(args.output) == "-" else f"Export {', '.join(args.playlists) or 'every playlist'}"
        ),
    )
)
