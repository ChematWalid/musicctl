"""Records each run that changes, plays or sends something in the activity log, without its secrets."""

from __future__ import annotations

import argparse
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from .actions import Action
from .core.activity import ActivityLog, Entry, Kind, Origin, State
from .core.config import MusicConfig
from .core.jobs import current_job
from .core.secrets import HIDDEN, redact
from .errors import EXIT_CANCELLED, EXIT_PARTIAL, MusicctlError, ProgramMissingError, UnreadableError
from .platform import programs
from .platform.timers import started_by_timer
from .ui.output import Output

log = logging.getLogger("musicctl")

_URL_SECRET = re.compile(
    r"([?&#][^=&#\s]*(?:secret|passw|token|key|code|sig|state)[^=&#\s]*=)[^&#\s'\"]+", re.IGNORECASE
)
MAX_SUMMARY_LINES = 3
DONE = {
    **{"Add": "Added", "Begin": "Began", "Change": "Changed", "Clean": "Cleaned", "Copy": "Copied"},
    **{"Create": "Created", "Delete": "Deleted", "Edit": "Edited", "Embed": "Embedded", "Export": "Exported"},
    **{
        "Fill": "Filled",
        "Import": "Imported",
        "Install": "Installed",
        "Keep": "Kept",
        "Log": "Logged",
        "Make": "Made",
    },
    **{"Measure": "Measured", "Merge": "Merged", "Move": "Moved", "Pull": "Pulled", "Push": "Pushed"},
    **{"Rebuild": "Rebuilt", "Refresh": "Refreshed", "Remove": "Removed", "Rename": "Renamed"},
    **{"Repair": "Repaired", "Restore": "Restored", "Save": "Saved", "Shuffle": "Shuffled", "Sort": "Sorted"},
    **{
        "Submit": "Submitted",
        "Sync": "Synced",
        "Tag": "Tagged",
        "Transcribe": "Transcribed",
        "Turn": "Turned",
    },
    **{"Undo": "Undid", "Unpin": "Unpinned"},
}
"""The first words of titles, and what they become when the run has ended well."""
_HELD: dict[tuple[Path, str], Entry] = {}
"""Runs of this process that lacked a program. The same command, run again, goes on in the entry of the first."""
SHARED = 6
"""An error message may quote only a part of a secret."""


def origin() -> Origin:
    """Who asked for the command that is running."""
    job = current_job()
    if job is not None:
        return "gui" if job.client == "gui" else "serve"
    return "timer" if started_by_timer() else "terminal"


def _clean(text: str) -> str:
    return _URL_SECRET.sub(rf"\1{HIDDEN}", str(redact(text)))


def command_line(argv: list[str], hidden: list[str]) -> str:
    """`argv` as one line for the log; `hidden` are argument values that must not be in it."""
    words = []
    for word in redact(argv):
        for value in hidden:
            if word == value or word.endswith(f"={value}"):
                word = word.removesuffix(value) + HIDDEN
        words.append(_clean(word))
    return _without(programs.command_line(words), hidden)


def _without(text: str, hidden: list[str]) -> str:
    """`text` without the words that have `SHARED` characters in a row with a `hidden` value."""
    secret = "\n".join(hidden)

    def checked(found: re.Match[str]) -> str:
        word = found[0]
        return HIDDEN if any(word[i : i + SHARED] in secret for i in range(len(word) - SHARED + 1)) else word

    return re.sub(r"\S+", checked, text)


def _summary(message: str) -> str | None:
    """
    The result in one line: what the command prints for people, without its details (indented lines).

    The last line has the totals.
    """
    lines = [line for line in message.splitlines() if line.strip() and not line[0].isspace()]
    if len(lines) > MAX_SUMMARY_LINES:
        lines = [f"{lines[-1]} (and {len(lines) - 1} more lines)"]
    return _clean("; ".join(lines)) or None


def done(title: str, result: str) -> str:
    """`title` of a run that ended well: `Synced Spotify: 12 new songs`."""
    parts = [part.partition(" ") for part in title.split("; ")]
    text = "; ".join(f"{DONE.get(verb, verb)}{space}{rest}" for verb, space, rest in parts)
    return f"{text}: {result}" if result and len(parts) == 1 else text


def _went_well(out: Output, code: int) -> bool:
    """Whether the run did its work, though some songs may be missing."""
    return not out.none_got and (code == 0 or (code == EXIT_PARTIAL and out.only_missing))


def _logged(out: Output, code: int) -> tuple[str, Action]:
    """Why a command failed that raised nothing, and what helps."""
    text, action = out.problem()
    return text or f"It ended with exit code {code}.", action


def _raised(exc: BaseException) -> tuple[str, Action]:
    """The same for an error."""
    return str(exc) or type(exc).__name__, exc.action if isinstance(exc, MusicctlError) else ""


def _end(journal: ActivityLog, entry: Entry, why: str | None, out: Output, hidden: list[str]) -> None:
    """Record how a run ended, without the `hidden` values."""
    entry = replace(entry, removed=out.removed, missing=out.missing)
    error = why and _without(_clean(why), hidden)
    summary = None if hidden else _summary(out.message)
    try:
        journal.finish(entry, entry.state, entry.seconds, error, summary)
    except (OSError, UnreadableError) as exc:
        log.warning("The end of this run is not recorded: %s", exc)


def _begun(journal: ActivityLog, line: str, title: str, kind: Kind) -> Entry:
    """The entry of a run that begins, or goes on."""
    held = _HELD.pop((journal.path, line), None)
    if held:
        return journal.resume(replace(held, title=title))
    return journal.start(origin(), line, title, kind)


class Outcome:
    """Receives the exit code of a recorded run."""

    code: int = 0


@contextmanager
def recorded(cfg: MusicConfig, args: argparse.Namespace, argv: list[str], out: Output) -> Iterator[Outcome]:
    """
    Record the run inside the block. A log that cannot be written is a warning, never a failure.

    `KeyboardInterrupt` is also a cancelled job. The secrets are asked for again at the end: by then the
    command may have read one from stdin.
    """
    outcome = Outcome()
    title = "" if args.dry_run else args.spec.title_of(args)
    if not title:
        yield outcome
        return
    hidden = args.spec.secrets_of(args)
    journal, began = ActivityLog(cfg.state_dir), time.monotonic()
    try:
        line = command_line(argv, hidden)
        entry = _begun(journal, line, _without(_clean(title), hidden), args.spec.kind_of(args))
    except (OSError, UnreadableError) as exc:
        log.warning("This run is not recorded: %s", exc)
        yield outcome
        return
    state: State = "failed"
    why: tuple[str | None, Action] = None, ""
    try:
        yield outcome
        if _went_well(out, outcome.code):
            state = "done"
            entry = replace(entry, title=done(entry.title, out.result))
        else:
            state = "cancelled" if outcome.code == EXIT_CANCELLED else "failed"
            why = _logged(out, outcome.code)
    except KeyboardInterrupt:
        state = "cancelled"
        raise
    except BaseException as exc:
        why = _raised(exc)
        out.needs = exc.program if isinstance(exc, ProgramMissingError) else ""
        raise
    finally:
        if out.needs:
            _HELD[journal.path, line] = entry
        entry = replace(entry, state=state, seconds=time.monotonic() - began, action=why[1])
        _end(journal, entry, why[0], out, args.spec.secrets_of(args))
