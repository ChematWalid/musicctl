"""Whether there is a new version, and all that a client needs to tell the user about it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from ..core.config import MusicConfig
from ..errors import TarabError
from . import files, installed, memory, release
from .kinds import Kind, to_update
from .memory import Known, Own
from .mode import OFF, mode
from .release import Release
from .source import NotReachedError, page

log = logging.getLogger("tarab")


def look(cfg: MusicConfig, dry_run: bool = False, by_hand: bool = True) -> Known:
    """Ask GitHub, and remember the answer. Raises `NotReachedError`, or `TarabError` for a strange answer."""
    found, now, own_version = release.newest(), _now(), installed.oldest()

    def with_answer(known: Known) -> Known:
        before, own = known.release, known.own
        if before and before.version == own_version != found.version:
            own = Own(own_version, before.notes, known.checked)
        return replace(known, release=found, checked=now, own=own)

    known = _remembered(cfg, memory.load(cfg.state_dir), with_answer, dry_run)
    return _with_own_notes(cfg, known, dry_run, by_hand)


def look_if_due(cfg: MusicConfig, dry_run: bool = False) -> tuple[Known, bool]:
    """What is known, and whether GitHub was asked for it: at most once a day, and never in the mode `OFF`."""
    known = memory.load(cfg.state_dir)
    if mode(cfg) == OFF:
        return known, False
    if not known.is_due:
        return _with_own_notes(cfg, known, dry_run, by_hand=False), False
    try:
        return look(cfg, dry_run, by_hand=False), True
    except NotReachedError as exc:
        log.info("%s", exc)
        return known, False


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _remembered(cfg: MusicConfig, known: Known, work: Callable[[Known], Known], dry_run: bool) -> Known:
    return work(known) if dry_run else memory.change(cfg.state_dir, work)


def _with_own_notes(cfg: MusicConfig, known: Known, dry_run: bool, by_hand: bool) -> Known:
    """Ask GitHub for the notes of this Tarab if they are not known. They are no reason for an error."""
    version = installed.oldest()
    if known.notes_of(version) or not (by_hand or known.may_ask_for_notes_of(version)):
        return known
    try:
        notes = release.notes_of(version)
    except TarabError as exc:
        log.debug("What is new in Tarab %s is not known: %s", version, exc)
        notes = ""
    own = Own(version, notes, _now())
    return _remembered(cfg, known, lambda now: replace(now, own=own), dry_run)


def is_new(known: Known) -> bool:
    """Whether the newest release is newer than the command or the GUI."""
    return known.release is not None and installed.is_older_than(known.release.version)


def _lacks(kind: Kind, new: Release) -> str:
    """Why `new` cannot be installed: a file that this computer needs is not in it."""
    missing = [name for name in kind.files(new) if name not in new.files]
    return f"Tarab {new.version} has no {missing[0]}: wait for the next version." if missing else ""


def why_not(kind: Kind, known: Known) -> str:
    """Why the newest version cannot be put in place, with what to do ("" when it can)."""
    return kind.problem() or (_lacks(kind, known.release) if known.release and is_new(known) else "")


def described(cfg: MusicConfig, known: Known, looked: bool) -> dict[str, Any]:
    """All of it as JSON; docs/GUIDE.md describes it."""
    new, version = known.release, installed.oldest()
    kind = to_update(new)
    why = why_not(kind, known)
    names = kind.files(new) if new else []
    return {
        "installed": version,
        "newest": new.version if new else version,
        "is_newer": is_new(known),
        "only_gui": new is not None and installed.only_the_gui_is_older_than(new.version),
        "skipped": new is not None and known.skipped == new.version,
        "notes": new.notes if new else "",
        "installed_notes": known.notes_of(version),
        "url": page(new.version if new else version),
        "published": new.published if new else "",
        "size": sum(new.files[name].size for name in names if name in new.files) if new else 0,
        "ready": is_new(known) and new is not None and files.are_here(cfg.state_dir, new, names),
        "kind": kind.name,
        "possible": not why,
        "why_not": why,
        "checked": known.checked,
        "looked": looked,
        "mode": mode(cfg),
        "failed": memory.failure(cfg.state_dir, known, version),
    }
