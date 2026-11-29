"""`musicctl lyrics`: check, fix, or show synced lyrics live."""

from __future__ import annotations

import argparse
from typing import Any

from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL, UsageError
from ..lyrics.fix import audio_files, fix
from ..lyrics.live import run_live
from ..lyrics.player import CliampFollower
from .base import CommandSpec, Context, register

STATE_HELP = {
    "ready": "timed lyrics where players look (cliamp highlights them)",
    "fixable": "timed lyrics only in .lrc/SYLT (fix embeds them)",
    "plain": "untimed lyrics (fix fetches timed ones)",
    "missing": "no lyrics (fix fetches them)",
}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `lyrics`."""
    p.add_argument("action", choices=["live", "check", "fix"], nargs="?", default="live")
    p.add_argument(
        "--no-fetch", action="store_true", help="fix: only embed lyrics you already have (no LRCLIB)"
    )


def run(ctx: Context) -> int:
    """Execute `lyrics`."""
    if ctx.args.action == "live":
        if ctx.out.json_mode:
            raise UsageError("lyrics live is interactive; use `lyrics check --json` for data.")
        run_live(CliampFollower(), ctx.cfg.state_dir)
        return 0
    files = audio_files(ctx.cfg.tracks_dir)
    bar = ctx.steps()
    check_only = ctx.args.action == "check"
    if check_only or ctx.dry_run:
        report = fix(files, fetch=not ctx.args.no_fetch and not check_only, dry_run=True, progress=bar)
    else:
        with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
            report = fix(files, fetch=not ctx.args.no_fetch, progress=bar)
    bar.finish("Lyrics done")
    payload: dict[str, Any] = {
        "states": dict(report.states),
        "embedded": report.embedded,
        "fetched": report.fetched,
        "not_found": report.not_found,
        "failed": report.failed,
    }
    lines = [f"  {report.states.get(s, 0):5d}  {s:<8} {why}" for s, why in STATE_HELP.items()]
    if not check_only:
        verb = "would " if ctx.dry_run else ""
        lines.append(
            f"\n{verb}embed {report.embedded}, {verb}fetch {report.fetched}, not found {len(report.not_found)}, failed {report.failed}"
        )
    ctx.out.emit(payload, "\n".join(lines))
    return EXIT_PARTIAL if report.failed else 0


COMMAND = register(
    CommandSpec(
        "lyrics", "Synced lyrics: live view following cliamp, check, fix", configure, run, mutates=False
    )
)
