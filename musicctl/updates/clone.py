"""A musicctl that runs from a clone of the repository: it is only ever moved forward, on `main`."""

from __future__ import annotations

import os
import tarfile
from collections.abc import Sequence
from pathlib import Path

from ..errors import MusicctlError
from . import swap, with_uv
from .programs import needed, run

BRANCH, REMOTE = "main", "origin"
NOTHING_ELSE_RUNS = ("-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false")
"""The hooks of the clone are for the work of its user, and could stop an update or change files."""
ONLY_FORWARD = ("--ff-only", "--no-squash", "--no-autostash", "--no-overwrite-ignore")
"""Settings of the user may say otherwise, and git replaces files that it ignores unless it is told not to."""
THERE = f"refs/remotes/{REMOTE}/{BRANCH}"
SOURCE = "source"
"""In the stage: the code of the release, to try it before the clone has it."""


def _folder() -> Path:
    if clone := with_uv.receipt().clone:
        return clone
    raise MusicctlError("This musicctl does not run from a clone. Nothing was changed.")


def _git(*words: str) -> str:
    return run(
        [needed("git"), "--no-optional-locks", *NOTHING_ELSE_RUNS, "-C", _folder(), *words],
        f"git {words[0]} did not work in {_folder()}",
    ).strip()


def _is_part(older: str, newer: str) -> bool:
    """Whether `newer` has all commits of `older`."""
    return _git("rev-list", "--count", older, f"^{newer}", "--") == "0"


def lasting_problem() -> str:
    """Why this installation can never be updated ("" when it can)."""
    if not (_folder() / ".git").exists():
        return f"{_folder()} is no clone: get the new version there, the way the present one came."
    return with_uv.lasting_problem()


def problem() -> str:
    """Why the clone cannot go forward now ("" when it can). What the user did there is never touched."""
    if why := lasting_problem():
        return why
    folder = _folder()
    if (branch := _git("rev-parse", "--abbrev-ref", "HEAD")) != BRANCH:
        return f"{folder} is on {branch}, not on {BRANCH}: go back to {BRANCH} first."
    if _git("status", "--porcelain", "--untracked-files=no"):
        return f"Files in {folder} are changed: commit them elsewhere or put them away first."
    if not _git("for-each-ref", THERE):
        return f"{folder} does not know {BRANCH} of {REMOTE}: run `git fetch` there first."
    if not _is_part("HEAD", THERE):
        return f"{folder} has commits that GitHub does not have: push them or move them to a branch first."
    return ""


def _fetch(version: str) -> str:
    """Get the release from GitHub into the clone, which stays where it is, and return its commit."""
    tag = f"refs/tags/v{version}"
    _git(
        "fetch", "--quiet", "--no-tags", "--no-prune", REMOTE, f"{tag}:{tag}", f"refs/heads/{BRANCH}:{THERE}"
    )
    commit = _git("rev-parse", "--verify", f"{tag}^{{commit}}")
    if not _is_part("HEAD", commit):
        raise MusicctlError(
            f"{_folder()} has commits that musicctl {version} does not have. Nothing was changed."
        )
    return commit


def prepare(folder: Path, version: str) -> None:
    """
    Try all of the new version while the clone is still at the old one. Raises `MusicctlError`.

    The environment is made from a copy of the code, and then written for the clone.
    """
    if why := problem():
        raise MusicctlError(why)
    commit = _fetch(version)
    source, packed = swap.stage() / SOURCE, swap.stage() / "source.tar"
    with swap.new_stage():
        with_uv.unpack_gui(folder, version)
        _git("archive", "--format=tar", f"--output={packed}", commit)
        with tarfile.open(packed) as code:
            code.extractall(source, filter="data")
        with_uv.make_environment(source, version, {source: _folder()})


def put(folder: Path, version: str, open_gui: Sequence[str]) -> str:
    """
    The environment and the GUI take their places, and then the clone goes forward. Raises `MusicctlError`.

    That comes last, as it is the only step that is never taken back; git refuses it when it would lose something.
    """
    with swap.swapped(version):
        with_uv.put_gui(version)
        if why := problem():
            raise MusicctlError(why)
        _git("merge", *ONLY_FORWARD, "--quiet", f"refs/tags/v{version}^{{commit}}")
    return ""
