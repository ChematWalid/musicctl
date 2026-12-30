"""`tarab reveal`: a song in the file manager."""

from __future__ import annotations

import argparse

from ..errors import TarabError
from ..platform.file_manager import reveal
from .base import CommandSpec, Context, register


def _configure(p: argparse.ArgumentParser) -> None:
    p.add_argument("file", metavar="FILE", help="Filename in Tracks/")


def run_reveal(ctx: Context) -> int:
    """Execute `reveal`."""
    file = ctx.cfg.tracks_dir / ctx.args.file
    if not file.is_file():
        raise TarabError(f"There is no such file: {file}")
    selected = False if ctx.dry_run else reveal(file)
    ctx.out.emit({"file": ctx.args.file, "folder": str(file.parent), "selected": selected}, str(file))
    return 0


register(
    CommandSpec("reveal", "Show a song in the file manager", _configure, run_reveal, mutates=False),
)
