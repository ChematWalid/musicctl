"""`musicctl lyrics`: check, fix, or show synced lyrics live."""

from __future__ import annotations

import argparse
from typing import Any

from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL, UsageError
from ..lyrics.fix import FixOptions, audio_files, fix
from ..lyrics.live import run_live
from ..lyrics.player import CliampFollower
from ..lyrics.plugin import install_plugin
from .base import CommandSpec, Context, register

STATE_HELP = {
    "ready": "timed lyrics where players look (cliamp highlights them)",
    "fixable": "timed lyrics only in .lrc/SYLT (fix embeds them)",
    "plain": "untimed lyrics (fix fetches timed ones)",
    "missing": "no lyrics (fix fetches them)",
}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `lyrics`."""
    p.add_argument("action", choices=["live", "check", "fix", "plugin"], nargs="?", default="live")
    p.add_argument(
        "--no-fetch", action="store_true", help="fix: only embed lyrics you already have (no LRCLIB)"
    )
    p.add_argument("--no-words", action="store_true", help="fix: skip word-by-word timing lookups")


def run(ctx: Context) -> int:
    """Execute `lyrics`."""
    if ctx.args.action == "live":
        if ctx.out.json_mode:
            raise UsageError("lyrics live is interactive; use `lyrics check --json` for data.")
        run_live(CliampFollower(), ctx.cfg.state_dir)
        return 0
    if ctx.args.action == "plugin":
        target = install_plugin()
        ctx.out.emit(
            {"installed": str(target)},
            f"Installed and trusted {target}. Restart cliamp, then press v until 'Lyrics' appears (V = fullscreen).",
        )
        return 0
    files = audio_files(ctx.cfg.tracks_dir)
    bar = ctx.steps()
    check_only = ctx.args.action == "check"
    fetch = not ctx.args.no_fetch and not check_only
    options = FixOptions.from_config(
        ctx.cfg,
        fetch_lines=fetch,
        fetch_words=fetch and not ctx.args.no_words,
        dry_run=check_only or ctx.dry_run,
    )
    if options.dry_run:
        report = fix(ctx.cfg, files, options, progress=bar)
    else:
        with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
            report = fix(ctx.cfg, files, options, progress=bar)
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
        "lyrics", "Synced lyrics: live view, cliamp plugin, check, fix", configure, run, mutates=False
    )
)
