"""
What musicctl did, from every place: `<state_dir>/activity.jsonl`, readable only by its owner.

A run is written when it starts and again when it ends; the last line with an id counts. Every
process appends under a lock, and the one that makes the file too long also shortens it.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Literal

from .fsutil import atomic_write_text

log = logging.getLogger("musicctl")

FILENAME = "activity.jsonl"
LOCK_FILENAME = "activity.lock"
MAX_BYTES = 1024 * 1024
KEPT_ENTRIES = 500
KEPT_BYTES = MAX_BYTES // 2
MAX_TEXT = 500
LOCK_SECONDS = 2.0

Origin = Literal["gui", "terminal", "timer", "serve"]
State = Literal["running", "done", "failed", "cancelled"]
Kind = Literal["change", "task", "playback"]
OLD_PLAYBACK = re.compile(
    r"Play .*|Pause|Pause or resume|Resume playback|Next track|Previous track|Stop playback"
)
"""Titles of playback in logs from before entries had a kind."""
AT_THE_END = tuple(f" has no {way} {noun}." for way in ("next", "previous") for noun in ("song", "track"))
"""How the errors at the end of a list end; older versions said "track"."""


@dataclass(frozen=True)
class Entry:
    """One run.

    Attributes:
        at: Start, ISO 8601 with offset.
        command: What was typed or sent, without secrets.
        title: The same in plain words.
        seconds: Duration; so far, while it runs.
        kind: `task`: long work that can be done again as it is (a sync, a download). `playback`: only
            recorded when it failed; what was played is in the history.
    """

    id: str
    at: str
    origin: Origin
    command: str
    title: str
    seconds: float = 0.0
    state: State = "running"
    error: str | None = None
    summary: str | None = None
    kind: Kind = "change"


def _process(pid: int) -> str:
    """Identity of a process, also after a reboot or when its number is used again ("" when it has ended)."""
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        # "pid (name) state ppid ... starttime", where the name may contain anything
        fields = Path(f"/proc/{pid}/stat").read_text(errors="replace").rpartition(")")[2].split()
    except OSError:
        return ""
    return f"{boot} {pid} {fields[19]}"


def _short(text: str) -> str:
    """One line of at most `MAX_TEXT` characters that every output can print."""
    line = " ".join(text.encode(errors="replace").decode().split())
    return line if len(line) <= MAX_TEXT else line[: MAX_TEXT - 1] + "…"


class ActivityLog:
    """The log of one state directory."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / FILENAME

    def start(self, origin: Origin, command: str, title: str, kind: Kind = "change") -> Entry:
        """Record that a run begins (playback: only return it). Raises `OSError` when the log cannot be written."""
        at = datetime.now().astimezone().isoformat(timespec="milliseconds")
        entry = Entry(uuid.uuid4().hex, at, origin, _short(command), _short(title), kind=kind)
        if kind != "playback":
            self._append(entry)
        return entry

    def finish(
        self, entry: Entry, state: State, seconds: float, error: str | None, summary: str | None
    ) -> None:
        """Record how a run ended; its title may be another one now. Raises `OSError` when the log cannot be written."""
        if entry.kind == "playback" and state != "failed":
            return
        self._append(
            replace(
                entry,
                title=_short(entry.title),
                state=state,
                seconds=round(seconds, 3),
                error=_short(error) if error else None,
                summary=_short(summary) if summary else None,
            )
        )

    def stamp(self) -> tuple[int, int] | None:
        """Changes whenever the log does (None: there is none yet)."""
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return None
        return st.st_mtime_ns, st.st_size

    def entries(self, limit: int | None = None) -> list[Entry]:
        """The newest `limit` runs (default: all that are kept), newest first."""
        return [_current(*row) for row in list(self._rows().values())[::-1][:limit]]

    def _rows(self) -> dict[str, tuple[Entry, str]]:
        """The last line of every run with the process that wrote it, in the order the runs started."""
        rows: dict[str, tuple[Entry, str]] = {}
        try:
            text = self.path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return rows
        for line in text.splitlines():
            try:
                row = json.loads(line)
                process = str(row.pop("process"))
                row.setdefault("kind", "playback" if OLD_PLAYBACK.fullmatch(row["title"]) else "change")
                entry = Entry(**row)
                datetime.fromisoformat(entry.at)
            except (ValueError, TypeError, KeyError, AttributeError):
                log.debug("Ignoring a damaged line of %s", self.path)
                continue
            rows[entry.id] = entry, process
        return {ident: row for ident, row in rows.items() if _counts(row[0])}

    def _append(self, entry: Entry) -> None:
        line = _line(entry, _process(os.getpid()))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            with os.fdopen(os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600), "r+b") as f:
                os.fchmod(f.fileno(), 0o600)
                size = f.seek(0, os.SEEK_END)
                if size and os.pread(f.fileno(), 1, size - 1) != b"\n":  # a write was cut short
                    line = "\n" + line
                f.write(line.encode())
            if size > MAX_BYTES:
                self._shorten()

    def _shorten(self) -> None:
        """Keep the newest runs, and every one that still runs however old it is."""
        kept: list[str] = []
        count, room = KEPT_ENTRIES, KEPT_BYTES
        for row in reversed(self._rows().values()):
            line = _line(*row)
            count, room = count - 1, room - len(line.encode())
            if (count >= 0 and room >= 0) or _current(*row).state == "running":
                kept.append(line)
        atomic_write_text(self.path, "".join(reversed(kept)), 0o600)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Not `library_lock`: this must also work for a job that was cancelled."""
        with self.path.with_name(LOCK_FILENAME).open("a") as handle:
            deadline = time.monotonic() + LOCK_SECONDS
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"{handle.name} stays locked") from None
                    time.sleep(0.01)
            yield


def _counts(entry: Entry) -> bool:
    """Whether it belongs in the log. Older versions also wrote playback that worked, or met the end of a list."""
    at_the_end = (entry.error or "").endswith(AT_THE_END)
    return entry.kind != "playback" or (entry.state == "failed" and not at_the_end)


def _line(entry: Entry, process: str) -> str:
    return json.dumps({**asdict(entry), "process": process}) + "\n"


def _current(entry: Entry, process: str) -> Entry:
    """`entry` as it is now: its process may have ended without a word."""
    if entry.state != "running":
        return entry
    words = process.split()  # empty without /proc
    if len(words) > 1 and process != _process(int(words[1])):
        return replace(entry, state="failed", error="It was ended before it could finish.")
    running = time.time() - datetime.fromisoformat(entry.at).timestamp()
    return replace(entry, seconds=round(max(0.0, running), 3))
