"""`musicctl restore`: bring back a `musicctl backup`, on this or another machine."""

from __future__ import annotations

import argparse
import zipfile
from dataclasses import asdict
from pathlib import Path

from ..backup import RestoreReport, apply_restore, plan_restore
from ..backup.config import PHONE_REACH
from ..core.downloading import take_turn
from ..core.lock import library_lock
from ..errors import UsageError
from ..themes.changes import LOCK as THEMES
from ..ui.plural import count
from .base import CommandSpec, Context, register


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `restore`."""
    p.add_argument("file", type=Path, help="File written by `musicctl backup`")
    p.add_argument(
        "--with-paths",
        action="store_true",
        help="Also take folders, addresses and programs from the backup (default: keep this machine's)",
    )


def _summary(report: RestoreReport, dry_run: bool) -> str:
    lines = [
        f"{'Would restore' if dry_run else 'Restored'} {count(len(report.playlists), 'playlist')} in "
        f"{report.playlists_dir}, {count(len(report.themes), 'theme')}, {count(len(report.state), 'state file')}, {count(report.lyrics, 'lyrics file')}, "
        f"{count(report.audio_added, 'audio file')}; config: {report.config}."
    ]
    if report.themes_not_used:
        lines.append(
            "Themes that this version of musicctl cannot read, so they were left out: "
            f"{'; '.join(report.themes_not_used)}. They are still in the backup: a newer musicctl may be able to read them."
        )
    if report.audio_kept:
        lines.append(f"Already here, so kept as they are: {count(report.audio_kept, 'audio file')}.")
    if report.paths_not_used:
        lines.append(
            f"This machine's folders, addresses and programs are kept; not used: {', '.join(report.paths_not_used)} "
            "(--with-paths uses them: only for a backup of your own)."
        )
    if ".".join(PHONE_REACH) in report.paths_not_used:
        lines.append(
            "The phone does not get here through the network at home, as in the backup: that is decided on this "
            "computer. Choose it in the settings of the GUI (Phone, “How the phone gets here”) or with "
            "`musicctl config set phone.reach home`."
        )
    if report.queries_not_used:
        lines.append(
            f"Not followed, as they are no links of Spotify: {', '.join(report.queries_not_used)}. "
            "If you typed them yourself, add them again to [spotify] queries in config.toml."
        )
    if report.missing_audio:
        lines.append(
            f"In these playlists, {count(report.missing_audio, 'song')} without an audio file here. "
            "Copy the audio to Tracks/ before you run `doctor --fix`, which removes such entries."
        )
    if not dry_run:
        lines.append(f"The previous state is in {report.safety_backup}")
        lines.append("Run `musicctl players sync` to update your players.")
    return "\n".join(lines)


def run(ctx: Context) -> int:
    """Execute `restore`."""
    path = ctx.args.file.expanduser()
    if not path.is_file():
        raise UsageError(f"No such file: {path}")
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
        raise UsageError(f"{path} is not a musicctl backup: {exc}") from exc
    with archive as zf:
        plan = plan_restore(ctx.cfg, zf, with_paths=ctx.args.with_paths)
        report = plan.report
        if not ctx.dry_run:
            bar = ctx.steps()
            take_turn()
            seconds = ctx.args.lock_timeout
            with ctx.changing(), library_lock(ctx.cfg.state_dir, timeout=seconds, filename=THEMES):
                report = apply_restore(ctx.cfg, zf, plan, progress=bar)
            bar.finish("Restored")
    ctx.out.emit(asdict(report), _summary(report, ctx.dry_run))
    return 0


COMMAND = register(
    CommandSpec(
        "restore",
        "Bring back a backup made with `backup`",
        configure,
        run,
        locks_itself=True,
        without_library=("*",),
        title=lambda args: f"Restore the backup {args.file.name}",
    )
)
