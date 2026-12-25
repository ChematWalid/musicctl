"""`musicctl backup`: save playlists, pins, state, lyrics files and config in one portable file."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ..backup import create_backup
from ..errors import EXIT_PARTIAL
from ..ui.plural import count
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `backup`."""
    p.add_argument(
        "-o", "--output", type=Path, default=Path("."), help="File to create, or a folder (default: .)"
    )
    p.add_argument("--audio", action="store_true", help="Also include the audio files (large)")


def run(ctx: Context) -> int:
    """Execute `backup`."""
    target = ctx.args.output.expanduser().resolve()
    if target.is_dir():
        target /= f"musicctl-backup-{datetime.now():%Y%m%d-%H%M%S}.zip"
    bar = ctx.steps()
    report = create_backup(ctx.cfg, target, ctx.args.audio, dry_run=ctx.dry_run, progress=bar)
    bar.finish("Backup written")
    for problem in report.problems:
        log.warning("Not in the backup: %s", problem)
    audio = count(report.audio, "audio file") if ctx.args.audio else "no audio (add it with --audio)"
    ctx.out.emit(
        asdict(report),
        f"{'Would write' if ctx.dry_run else 'Wrote'} {target}: {count(report.playlists, 'playlist')}, "
        f"{count(len(report.state), 'state file')}, {count(report.lyrics, 'lyrics file')}, "
        f"{count(report.themes, 'theme') + ', ' if report.themes else ''}"
        f"{'config, ' if report.config else 'no config, '}{audio}.\n"
        "Passwords, tokens and logins are never included; on a new machine set them up again."
        + "".join(f"\n  left out: {name}" for name in report.secrets_left_out),
    )
    return EXIT_PARTIAL if report.problems else 0


COMMAND = register(
    CommandSpec(
        "backup",
        "Save playlists, pins, state and config in one portable file",
        configure,
        run,
        title="Make a backup",
        kind="task",
    )
)
