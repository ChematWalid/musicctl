"""`tarab lyrics`: check, fix, transcribe, read, edit, remove, or show synced lyrics live."""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict
from functools import partial
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from ..core.lock import library_lock
from ..core.naming import fold
from ..core.progress import StepProgress
from ..errors import EXIT_PARTIAL, TarabError, UsageError
from ..lyrics.fix import FixOptions, LyricsReport, audio_files, fix, state_of
from ..lyrics.origins import Origins
from ..lyrics.player import CliampFollower
from ..lyrics.plugin import install_plugin
from ..lyrics.transcribe import TranscribeReport, Whisper, skip_reason, transcribe_all
from ..query.text import read_tracks
from ..ui.rtl import terminal_mode
from .base import CommandSpec, Context, register
from .lyrics_by_hand import BY_HAND

log = logging.getLogger("tarab")

LOCK_FILENAME = "lyrics.lock"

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
        help="fix, check: only these songs, by file name or a part of it (default: all); "
        "transcribe: the same (default: read songs from stdin); read, edit, remove: the same, and never all",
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
    p.add_argument(
        "--from",
        dest="from_file",
        metavar="FILE",
        help="edit: a .lrc or a text with the new lyrics (- is stdin)",
    )
    p.add_argument(
        "--text",
        help="edit: the new lyrics, as `text` of `read --json`: [mm:ss.cc] in front of each line, <mm:ss.cc> of words",
    )
    p.add_argument(
        "--lines", metavar="JSON", help='edit: the new lyrics as `read --json` has them: [{"start", "text"}]'
    )


def _requested_files(ctx: Context, report: TranscribeReport) -> list[Path]:
    """Library files named on the command line or stdin; names without one clear match go to `report`."""
    if not ctx.args.tracks:
        tracks = read_tracks(ctx.store)
        report.failed |= {t.label: "not in the library" for t in tracks if not t.filename}
        return [ctx.cfg.tracks_dir / t.filename for t in tracks if t.filename]
    files, unclear = _named_files(ctx)
    report.failed |= unclear
    return files


def _named_files(ctx: Context) -> tuple[list[Path], dict[str, str]]:
    """The library files that the names on the command line mean, and why others mean none."""
    library = audio_files(ctx.cfg.tracks_dir)
    files: list[Path] = []
    unclear: dict[str, str] = {}
    for name in ctx.args.tracks:
        found = [p for p in library if name in (p.name, p.stem)]
        found = found or [p for p in library if fold(name) in fold(p.stem)]
        if len(found) == 1:
            files += found
        else:
            unclear[name] = f"matches {len(found)} songs" if found else "not in the library"
    return list(dict.fromkeys(files)), unclear


def _clearly_named(ctx: Context) -> list[Path]:
    """The same files. Raises `UsageError` if a name means none or several."""
    files, unclear = _named_files(ctx)
    if unclear:
        raise UsageError("; ".join(f"{name!r} {why}" for name, why in unclear.items()))
    return files


def _transcribe(ctx: Context) -> int:
    """Execute `lyrics transcribe`."""
    whisper = Whisper.from_config(ctx.cfg, ctx.args.language)
    report = TranscribeReport()
    files = list(dict.fromkeys(_requested_files(ctx, report)))
    for name, why in report.failed.items():
        log.warning("%s: %s", name, why)

    asked = len(ctx.args.tracks) == 1

    def why_not(path: Path) -> str:
        return skip_reason(path, ctx.args.force, Origins(ctx.cfg.state_dir), asked)

    def wanted() -> list[Path]:
        reasons = {p: why_not(p) for p in files}
        report.skipped = {p.name: why for p, why in reasons.items() if why}
        return [p for p, why in reasons.items() if not why]

    todo = wanted()
    if ctx.dry_run:
        payload = asdict(report) | {"would_transcribe": [p.name for p in todo]}
        ctx.out.emit(payload, "\n".join([f"would transcribe {p.name}" for p in todo] + _outcome(report)))
        return EXIT_PARTIAL if report.failed else 0
    bar = ctx.steps()
    if todo and not ctx.args.no_fetch:
        _fix(ctx, todo, FixOptions.from_config(ctx.cfg, fetch_words=False, removed_too=asked), bar)
        todo = wanted()
    transcribe_all(ctx.cfg, whisper, todo, report, why_not, ctx.args.lock_timeout, bar)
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
    if find_spec("_curses") is None:
        raise TarabError("lyrics live needs curses, which Python does not have on Windows.")
    from ..lyrics.live import run_live

    run_live(CliampFollower(), ctx.cfg.state_dir)
    return 0


def _plugin(ctx: Context) -> int:
    """Execute `lyrics plugin`. cliamp 3 does not tell plugins which terminal it runs in."""
    if ctx.dry_run:
        raise UsageError("The plugin would be copied to cliamp, and trusted there. Nothing was changed.")
    target = install_plugin()
    text = f"Installed and trusted {target}. Restart cliamp, then press v until 'Lyrics' appears (V = fullscreen)."
    rtl = {"kitty": '"kitty"', "off": "false"}.get(terminal_mode())
    if rtl and target.suffix == ".wasm":
        text += f"\nFor Arabic in this terminal, set rtl = {rtl} under [plugins.lyrics] in cliamp's config."
    ctx.out.emit({"installed": str(target)}, text)
    return 0


def _fix(ctx: Context, files: list[Path], options: FixOptions, progress: StepProgress) -> LyricsReport:
    """One run at a time looks for lyrics; the library is only locked while those of one song are written."""
    if options.dry_run:
        return fix(ctx.cfg, files, options, progress)
    lock = partial(library_lock, ctx.cfg.state_dir, timeout=ctx.args.lock_timeout)
    with lock(filename=LOCK_FILENAME):
        return fix(ctx.cfg, files, options, progress, changing=lock)


def _check_or_fix(ctx: Context) -> int:
    """
    Execute `lyrics check` and `lyrics fix`. Who names a song wants it to be looked for now.

    Only who names a single one also wants that if its lyrics were removed.
    """
    named = bool(ctx.args.tracks)
    files = _clearly_named(ctx) if named else audio_files(ctx.cfg.tracks_dir)
    bar = ctx.steps()
    check_only = ctx.args.action == "check"
    fetch = not ctx.args.no_fetch and not check_only
    options = FixOptions.from_config(
        ctx.cfg,
        fetch_lines=fetch,
        fetch_words=fetch and not ctx.args.no_words,
        dry_run=check_only or ctx.dry_run,
        again=named,
        removed_too=len(ctx.args.tracks) == 1,
    )
    report = _fix(ctx, files, options, bar)
    bar.finish("Lyrics done")
    _show_report(ctx, report, files if named else [])
    return EXIT_PARTIAL if report.failed else 0


def _show_report(ctx: Context, report: LyricsReport, named: list[Path]) -> None:
    """Print what `check` or `fix` found, and how it is now with each song in `named`."""
    payload: dict[str, Any] = {
        "states": dict(report.states),
        "embedded": report.embedded,
        "fetched": report.fetched,
        "words": report.words,
        "not_found": report.not_found,
        "failed": report.failed,
        "by_hand": report.by_hand,
    }
    if named:
        payload["songs"] = [
            {"file": path.name, "before": report.songs.get(path.name), "now": state_of(path)}
            for path in named
        ]
    lines = [f"  {report.states.get(s, 0):5d}  {s:<8} {why}" for s, why in STATE_HELP.items()]
    if ctx.args.action == "fix":
        verb = "would " if ctx.dry_run else ""
        lines.append(
            f"\n{verb}embed {report.embedded}, {verb}fetch {report.fetched}, not found {len(report.not_found)}, failed {report.failed}"
        )
    ctx.out.emit(payload, "\n".join(lines))


def _by_hand(ctx: Context) -> int:
    """Execute `lyrics read`, `edit` and `remove`."""
    return BY_HAND[ctx.args.action](ctx, _clearly_named(ctx))


ACTIONS = {
    "live": _live,
    "check": _check_or_fix,
    "fix": _check_or_fix,
    "plugin": _plugin,
    "transcribe": _transcribe,
    **dict.fromkeys(BY_HAND, _by_hand),
}
TAKES_SONGS = ("check", "fix", "transcribe", *BY_HAND)


def run(ctx: Context) -> int:
    """Execute `lyrics`."""
    action = ctx.args.action
    if action != "edit" and any(it is not None for it in (ctx.args.from_file, ctx.args.text, ctx.args.lines)):
        raise UsageError("--from, --text and --lines go with `lyrics edit`.")
    if ctx.args.tracks and action not in TAKES_SONGS:
        raise UsageError(f"`lyrics {action}` takes no song names; only {', '.join(TAKES_SONGS)} do.")
    return ACTIONS[action](ctx)


TITLES = {
    "fix": "Find lyrics",
    "plugin": "Install the cliamp lyrics plugin",
    "transcribe": "Transcribe lyrics",
    "edit": "Edit the lyrics of a song",
    "remove": "Remove lyrics",
}
"""What the activity log calls the actions that change something."""


COMMAND = register(
    CommandSpec(
        "lyrics",
        "Synced lyrics: live view, cliamp plugin, check, fix, transcribe, edit, remove",
        configure,
        run,
        mutates=False,
        interactive=("live",),
        title=lambda args: TITLES.get(args.action, ""),
        kind=lambda args: "change" if args.action in BY_HAND else "task",
    )
)
