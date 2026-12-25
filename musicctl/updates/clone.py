"""A musicctl that runs from a clone of the repository: it is only ever moved forward, on `main`."""

from __future__ import annotations

import tarfile
from collections.abc import Sequence
from pathlib import Path

from .. import __version__
from ..errors import MusicctlError
from . import forward, swap, with_uv
from .forward import Step, git

BRANCH, REMOTE = "main", "origin"
THERE = f"refs/remotes/{REMOTE}/{BRANCH}"


def _folder() -> Path:
    if clone := with_uv.receipt().clone:
        return clone
    raise MusicctlError("This musicctl does not run from a clone. Nothing was changed.")


def _git(*words: str) -> str:
    return git(_folder(), *words)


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
    before, commit = _git("rev-parse", "HEAD"), _fetch(version)
    source, packed = swap.source(), swap.stage() / "source.tar"
    with swap.new_stage():
        with_uv.unpack_gui(folder, version)
        _git("archive", "--format=tar", f"--output={packed}", commit)
        with tarfile.open(packed) as code:
            code.extractall(source, filter="data")
        forward.refuse_what_is_in_the_way(Step(str(_folder()), before, commit), source)
        with_uv.make_environment(source, version, {source: _folder()})


def put(folder: Path, version: str, open_gui: Sequence[str]) -> str:
    """
    The environment and the GUI take their places, and then the clone goes forward. Raises `MusicctlError`.

    The command has to start before that, still as the old version, and after it.
    """
    if why := problem():
        raise MusicctlError(why)
    after = _git("rev-parse", "--verify", f"refs/tags/v{version}^{{commit}}")
    step = Step(str(_folder()), _git("rev-parse", "HEAD"), after)
    forward.refuse_what_is_in_the_way(step, swap.source())
    with swap.swapped(version, step):
        with_uv.put_gui(version)
        with_uv.starts_as(__version__)
        forward.go(step)
        with_uv.starts_as(version)
    return ""
