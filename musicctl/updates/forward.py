"""The step of a clone from one commit to the release, and the way back when it is cut off. No work of the user is lost."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from itertools import batched
from pathlib import Path

from ..errors import MusicctlError
from ..platform.files import read_bytes, remove
from ..platform.processes import running
from .programs import needed, run

log = logging.getLogger("musicctl")

NOTHING_ELSE_RUNS = ("-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false")
"""The hooks of the clone are for the work of its user, and could stop an update or change files."""
ONLY_FORWARD = ("--ff-only", "--no-squash", "--no-autostash", "--no-overwrite-ignore")
"""Settings of the user may say otherwise, and git replaces files that it ignores unless it is told not to."""
ADDED = "A"
LONGEST_GIT = 60.0
LOOK_SECONDS = 0.1
AT_ONCE = 500
"""Files that one call of git is told."""


@dataclass(frozen=True)
class Step:
    """`before` and `after` are the commits."""

    clone: str
    before: str
    after: str


def git(clone: Path | str, *words: str, apart: bool = False) -> str:
    """What git says there. With `apart`, Ctrl+C in the terminal does not reach it. Raises `MusicctlError`."""
    command = [needed("git"), "--no-optional-locks", "--literal-pathspecs", *NOTHING_ELSE_RUNS, "-C", clone]
    return run([*command, *words], f"git {words[0]} did not work in {clone}", apart=apart).strip()


def _head(step: Step) -> str:
    return git(step.clone, "rev-parse", "HEAD")


def _changes(step: Step) -> list[tuple[str, str]]:
    """How each file differs between the two commits, by the letters of git, and its name."""
    words = git(
        step.clone, "diff-tree", "-r", "--no-renames", "--name-status", "-z", step.before, step.after
    ).split("\0")
    return list(zip(words[::2], words[1::2], strict=False))


def refuse_what_is_in_the_way(step: Step, source: Path) -> None:
    """Raises `MusicctlError` for a file that git does not know and the release in `source` has. It stays."""
    added = [name for how, name in _changes(step) if how == ADDED]
    there = [name for name in added if os.path.lexists(Path(step.clone, name))]
    if not there:
        return
    more = f" and {len(there) - 1} more" if len(there) > 1 else ""
    same = all(_is_begun(Path(step.clone, name), source / name) for name in there)
    advice = "They are the same as in the release: delete them." if same else "Move them away first."
    raise MusicctlError(
        f"In {step.clone} there are files that git does not know, but the new version has them: "
        f"{there[0]}{more}. {advice} Nothing was changed."
    )


def go(step: Step) -> None:
    """The clone goes forward. Raises `MusicctlError`; then `go_back` has to follow."""
    git(step.clone, "merge", *ONLY_FORWARD, "--quiet", step.after, apart=True)
    if _head(step) != step.after:
        raise MusicctlError(f"git did not move {step.clone} to the new version.")


def is_done(step: Step) -> bool:
    """Whether the clone is at the new version. A git that still works there is waited for."""
    _wait_for_git(step)
    return _head(step) == step.after


def go_back(step: Step, source: Path) -> None:
    """
    The clone is at the commit before again, also when git was cut off in the middle.

    Only what is surely of the release in `source` is taken back: a file that has its content, or the beginning of it,
    or that is missing. Every other one stays as it is, with a warning.
    """
    _wait_for_git(step)
    head = _head(step)
    if head == step.after:
        git(step.clone, "reset", "--keep", "--quiet", step.before, apart=True)
    if head != step.before:
        return
    changes = _changes(step)
    changed = set(git(step.clone, "diff", "--name-only", "--no-ext-diff", "-z", step.before).split("\0"))
    added = [name for how, name in changes if how == ADDED and os.path.lexists(Path(step.clone, name))]
    others = [name for how, name in changes if how != ADDED and name in changed]
    ours = {it for it in (*added, *others) if _is_begun(Path(step.clone, it), source / it)}
    _forget(step, [name for how, name in changes if how == ADDED and name in changed | ours])
    for name in ours.intersection(added):
        _remove_with_folders(Path(step.clone), name)
    for names in batched([it for it in others if it in ours], AT_ONCE):
        git(step.clone, "checkout", "--quiet", step.before, "--", *names, apart=True)
    if foreign := [it for it in (*added, *others) if it not in ours]:
        log.warning("Look at %s in %s: it is of no version of musicctl.", ", ".join(foreign), step.clone)


def _forget(step: Step, names: Sequence[str]) -> None:
    for some in batched(names, AT_ONCE):
        git(step.clone, "rm", "--cached", "--force", "--quiet", "--ignore-unmatch", "--", *some, apart=True)


def _is_begun(file: Path, released: Path) -> bool:
    """Whether `file` is what git makes of `released`, in full or not yet."""
    if not os.path.lexists(file):
        return True
    if file.is_symlink() or released.is_symlink():
        return file.is_symlink() and released.is_symlink() and file.readlink() == released.readlink()
    return file.is_file() and released.is_file() and read_bytes(released).startswith(read_bytes(file))


def _remove_with_folders(clone: Path, name: str) -> None:
    """Delete the file, and the folders that are empty then."""
    remove(clone / name, missing_ok=True)
    with suppress(OSError):
        for folder in list(Path(name).parents)[:-1]:
            (clone / folder).rmdir()


def _wait_for_git(step: Step) -> None:
    """
    Until no git works there. The lock of one that was killed is removed.

    Raises:
        MusicctlError: If it does not end.
    """
    lock = Path(step.clone, git(step.clone, "rev-parse", "--git-path", "index.lock"))
    deadline = time.monotonic() + LONGEST_GIT
    while lock.exists() and running("git"):
        if time.monotonic() > deadline:
            raise MusicctlError(f"git still works in {step.clone}. Start musicctl again when it has ended.")
        time.sleep(LOOK_SECONDS)
    remove(lock, missing_ok=True)
