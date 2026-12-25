"""An update of a clone: only forward, only on `main`, and never over anything of the user."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from musicctl import __version__
from tests.conftest import REAL_PATH, executable
from tests.updates.conftest import Ask
from tests.updates.releases import GUI, NEW, Computer, GitHub, packed

GIT = shutil.which("git", path=REAL_PATH)
CODE = "musicctl/__init__.py"
AS_SOMEBODY = ("-c", "user.name=a", "-c", "user.email=a@example.org", "-c", "init.defaultBranch=main")


def git(folder: Path, *words: str) -> str:
    environment = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    command = [str(GIT), "-C", str(folder), *AS_SOMEBODY, *words]
    return subprocess.run(
        command, env=environment, check=True, capture_output=True, encoding="utf-8"
    ).stdout.strip()


def commit(folder: Path, version: str) -> None:
    (folder / "musicctl").mkdir(exist_ok=True)
    (folder / CODE).write_text(f'__version__ = "{version}"\n')
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", version)


@pytest.fixture
def clone(computer: Computer, tmp_path: Path) -> Path:
    """It is at this version; its origin has the next one, and a commit after that."""
    work, origin, here = tmp_path / "work", tmp_path / "origin.git", tmp_path / "clone"
    for folder, how in ((work, ()), (origin, ("--bare",))):
        folder.mkdir()
        git(folder, "init", "-q", *how)
    git(work, "remote", "add", "origin", str(origin))
    commit(work, __version__)
    git(work, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", str(origin), str(here))
    commit(work, NEW)
    git(work, "tag", "-am", NEW, f"v{NEW}")
    commit(work, "99.0.1")
    git(work, "push", "-q", "origin", "main", f"v{NEW}")
    computer.receipt(f'editable = "{here}"')
    return here


def state(clone: Path) -> tuple[str, str, str]:
    return git(clone, "rev-parse", "HEAD"), git(clone, "status", "--porcelain", "--branch"), code(clone)


def code(clone: Path) -> str:
    return (clone / CODE).read_text()


def test_it_goes_forward_to_the_release_and_not_further(update: Ask, computer: Computer, clone: Path) -> None:
    (clone / "mine").write_text("untracked")
    now = update("check")["data"]
    assert (now["kind"], now["possible"], now["why_not"]) == ("checkout", True, "")
    assert update("install")["data"]["done"]
    assert code(clone) == f'__version__ = "{NEW}"\n' and git(clone, "branch", "--show-current") == "main"
    assert computer.versions == (NEW, NEW) and computer.left_over == []
    assert (clone / "mine").read_text() == "untracked"
    receipt = (computer.environment / "uv-receipt.toml").read_text()
    assert f'editable = "{clone}"' in receipt and "--editable" in computer.uv_was_told


@pytest.mark.parametrize("what", ["branch", "changed", "staged", "commit", "no origin"])
def test_what_is_not_as_github_has_it_is_left_alone(
    update: Ask, computer: Computer, clone: Path, what: str
) -> None:
    match what:
        case "branch":
            git(clone, "switch", "-qc", "work")
        case "changed" | "staged":
            (clone / CODE).write_text("mine")
            if what == "staged":
                git(clone, "add", "-A")
        case "commit":
            git(clone, "commit", "-q", "--allow-empty", "-m", "mine")
        case _:
            git(clone, "remote", "remove", "origin")
    before = state(clone)
    now = update("check")["data"]
    assert not now["possible"] and str(clone) in now["why_not"]
    assert update("install")["error"]["message"] == now["why_not"]
    assert state(clone) == before and computer.versions == ("old", "old")


HOOKS = ("post-merge", "reference-transaction", "post-index-change", "fsmonitor")


@pytest.mark.parametrize(
    "setting",
    [
        "merge.ff=false",
        "merge.autoStash=true",
        "pull.rebase=true",
        "fetch.prune=true",
        "fetch.pruneTags=true",
        "branch.main.mergeOptions=--squash",
        "branch.main.mergeOptions=--no-ff --no-commit",
        "tag.gpgSign=true",
        "core.hooksPath=HOOKS",
        "",
    ],
)
def test_hooks_and_settings_of_the_user_change_nothing(
    update: Ask, computer: Computer, clone: Path, tmp_path: Path, setting: str
) -> None:
    hooks = tmp_path / "hooks" if "HOOKS" in setting else clone / ".git/hooks"
    hooks.mkdir(exist_ok=True)
    git(clone, "tag", "mine")
    for name in HOOKS:
        (hooks / name).write_text(f"#!/bin/sh\necho {name} >> '{tmp_path}/ran'\nexit 1\n")
        executable(hooks / name)
    git(clone, "config", "core.fsmonitor", str(hooks / "fsmonitor"))
    if setting:
        name, _, value = setting.replace("HOOKS", str(hooks)).partition("=")
        git(clone, "config", name, value)
    (tmp_path / "ran").unlink(missing_ok=True)
    assert update("install")["data"]["done"]
    assert not (tmp_path / "ran").exists()
    git(clone, "config", "core.fsmonitor", "false")
    assert git(clone, "rev-parse", "HEAD") == git(clone, "rev-parse", f"v{NEW}^{{commit}}")
    assert git(clone, "status", "--porcelain") == "" and "mine" in git(clone, "tag").split()


def test_who_wants_signed_commits_only_gets_no_other(update: Ask, computer: Computer, clone: Path) -> None:
    git(clone, "config", "merge.verifySignatures", "true")
    head = git(clone, "rev-parse", "HEAD")
    assert "signature" in update("install")["error"]["message"]
    assert (
        git(clone, "rev-parse", "HEAD") == head
        and computer.versions == ("old", "old")
        and computer.left_over == []
    )


@pytest.mark.parametrize("ignored", [False, True])
def test_a_file_that_would_be_overwritten_stays_and_all_is_as_before(
    update: Ask, computer: Computer, clone: Path, tmp_path: Path, ignored: bool
) -> None:
    """git refuses the last step, when the command and the GUI are in place already."""
    work = tmp_path / "work"
    git(work, "reset", "-q", "--hard", f"v{NEW}")
    (work / "mine").write_text("theirs")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "more")
    git(work, "tag", "-fam", NEW, f"v{NEW}")
    git(work, "push", "-qf", "origin", "main", f"v{NEW}")
    (clone / "mine").write_text("untracked")
    if ignored:
        (clone / ".git/info/exclude").write_text("mine\n")
    head = git(clone, "rev-parse", "HEAD")
    assert "mine" in update("install")["error"]["message"]
    assert (clone / "mine").read_text() == "untracked" and git(clone, "rev-parse", "HEAD") == head
    assert computer.versions == ("old", "old") and computer.left_over == []


def test_when_the_gui_fails_the_clone_has_not_moved(
    update: Ask, computer: Computer, clone: Path, github: GitHub
) -> None:
    github.files[f"{GUI}.tar.gz"] = packed("exit 1")
    before = code(clone), git(clone, "rev-parse", "HEAD")
    assert not update("install")["ok"]
    assert (code(clone), git(clone, "rev-parse", "HEAD")) == before
    assert computer.versions == ("old", "old") and computer.left_over == []


def test_a_look_writes_nothing_into_the_clone(update: Ask, clone: Path) -> None:
    before = {it: it.stat().st_mtime_ns for it in clone.rglob("*")}
    os.utime(clone / CODE)
    before[clone / CODE] = (clone / CODE).stat().st_mtime_ns
    update("check")
    assert {it: it.stat().st_mtime_ns for it in clone.rglob("*")} == before
