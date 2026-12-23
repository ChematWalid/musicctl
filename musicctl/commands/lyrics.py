"""`musicctl lyrics`: check, fix, transcribe, or show synced lyrics live."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..core.lock import library_lock
from ..core.naming import fold
from ..errors import EXIT_PARTIAL, UsageError
from ..lyrics.fix import FixOptions, audio_files, fix
from ..lyrics.live import run_live
from ..lyrics.player import CliampFollower
from ..lyrics.plugin import install_plugin
from ..lyrics.transcribe import TranscribeReport, Whisper, skip_reason, transcribe_all
from ..query.text import read_tracks
from ..ui.rtl import terminal_mode
from .base import CommandSpec, Context, register

log = logging.getLogger("musicctl")

STATE_HELP = {
    "ready": "timed lyrics where players look (cliamp highlights them)",
    "fixable": "timed lyrics only in .lrc/SYLT (fix embeds them)",
    "machine": "speech-to-text guesses (fix looks for real ones)",
    "plain": "untimed lyrics (fix fetches timed ones)",
    "missing": "no lyrics (fix fetches them)",
}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `lyrics`."""
    p.add_argument("action", choices=list(ACTIONS), nargs="?", default="live")
    p.add_argument(
        "tracks",
        nargs="*",
        metavar="TRACK",
        help="transcribe: filename in Tracks/ or part of the name (default: read tracks from stdin)",
    )
    p.add_argument(
        "--no-fetch",
        action="store_true",
        help="fix: only embed lyrics you already have (no LRCLIB); transcribe: do not look for real lyrics first",
    )
    p.add_argument("--no-words", action="store_true", help="fix: skip word-by-word timing lookups")
    p.add_argument(
        "--language",
        default="auto",
        metavar="LANG",
        help="transcribe: sung language, e.g. ar (default: auto)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="transcribe: redo machine-made lyrics (real ones are always kept)",
    )


def _requested_files(ctx: Context, report: TranscribeReport) -> list[Path]:
    """Library files named on the command line or stdin; names without one clear match go to `report`."""
    if not ctx.args.tracks:
        tracks = read_tracks(ctx.store)
        report.failed |= {t.label: "not in the library" for t in tracks if not t.filename}
        return [ctx.cfg.tracks_dir / t.filename for t in tracks if t.filename]
    library = audio_files(ctx.cfg.tracks_dir)
    files = []
    for name in ctx.args.tracks:
        found = [p for p in library if name in (p.name, p.stem)]
        found = found or [p for p in library if fold(name) in fold(p.stem)]
        if len(found) == 1:
            files += found
        else:
            report.failed[name] = f"matches {len(found)} tracks" if found else "not in the library"
    return files


def _transcribe(ctx: Context) -> int:
    """Execute `lyrics transcribe`."""
    whisper = Whisper.from_config(ctx.cfg, ctx.args.language)
    report = TranscribeReport()
    files = list(dict.fromkeys(_requested_files(ctx, report)))
    for name, why in report.failed.items():
        log.warning("%s: %s", name, why)

    def wanted() -> list[Path]:
        reasons = {p: skip_reason(p, ctx.args.force) for p in files}
        report.skipped = {p.name: why for p, why in reasons.items() if why}
        return [p for p, why in reasons.items() if not why]

    todo = wanted()
    if ctx.dry_run:
        payload = asdict(report) | {"would_transcribe": [p.name for p in todo]}
        ctx.out.emit(payload, "\n".join([f"would transcribe {p.name}" for p in todo] + _outcome(report)))
        return EXIT_PARTIAL if report.failed else 0
    bar = ctx.steps()
    if todo and not ctx.args.no_fetch:
        with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
            fix(ctx.cfg, todo, FixOptions.from_config(ctx.cfg, fetch_words=False), progress=bar)
        todo = wanted()
    transcribe_all(ctx.cfg, whisper, todo, report, ctx.args.force, ctx.args.lock_timeout, bar)
    bar.finish("Transcription done")
    ctx.out.emit(asdict(report), "\n".join(_outcome(report)))
    return EXIT_PARTIAL if report.failed else 0


def _outcome(report: TranscribeReport) -> list[str]:
    return [
        *(f"transcribed {name}" for name in report.written),
        *(f"no words recognised, nothing written: {name}" for name in report.no_speech),
        *(f"skipped {name}: {why}" for name, why in report.skipped.items()),
        f"{len(report.written)} transcribed, {len(report.no_speech)} without words, "
        f"{len(report.skipped)} skipped, {len(report.failed)} failed",
    ]


def _live(ctx: Context) -> int:
    """Execute `lyrics live`."""
    if ctx.out.json_mode:
        raise UsageError("lyrics live is interactive; use `lyrics check --json` for data.")
    run_live(CliampFollower(), ctx.cfg.state_dir)
    return 0


def _plugin(ctx: Context) -> int:
    """Execute `lyrics plugin`."""
    target = install_plugin()
    text = f"Installed and trusted {target}. Restart cliamp, then press v until 'Lyrics' appears (V = fullscreen)."
    rtl = {"kitty": '"kitty"', "off": "false"}.get(terminal_mode())
    if rtl and target.suffix == ".wasm":  # cliamp 3 does not tell plugins which terminal it runs in
        text += f"\nFor Arabic in this terminal, set rtl = {rtl} under [plugins.lyrics] in cliamp's config."
    ctx.out.emit({"installed": str(target)}, text)
    return 0


def _check_or_fix(ctx: Context) -> int:
    """Execute `lyrics check` and `lyrics fix`."""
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


ACTIONS = {
    "live": _live,
    "check": _check_or_fix,
    "fix": _check_or_fix,
    "plugin": _plugin,
    "transcribe": _transcribe,
}


def run(ctx: Context) -> int:
    """Execute `lyrics`."""
    action = ctx.args.action
    if ctx.args.tracks and action != "transcribe":
        raise UsageError(f"`lyrics {action}` takes no track names; only `transcribe` does.")
    return ACTIONS[action](ctx)


TITLES = {
    "fix": "Repair the lyrics",
    "plugin": "Install the cliamp lyrics plugin",
    "transcribe": "Transcribe lyrics",
}
"""What the activity log calls the actions that change something."""


COMMAND = register(
    CommandSpec(
        "lyrics",
        "Synced lyrics: live view, cliamp plugin, check, fix, transcribe",
        configure,
        run,
        mutates=False,
        interactive=("live",),
        title=lambda args: TITLES.get(args.action, ""),
        kind="task",
    )
)
