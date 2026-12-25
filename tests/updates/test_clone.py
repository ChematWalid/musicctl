"""An update of a clone: only forward, only on `main`, and never over anything of the user."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from musicctl import __version__
from musicctl.errors import MusicctlError
from musicctl.updates import clone as clones
from musicctl.updates import forward, mark, programs, swap
from tests.conftest import REAL_PATH, executable
from tests.updates.conftest import Ask
from tests.updates.releases import GUI, NEW, Computer, GitHub, packed

GIT = shutil.which("git", path=REAL_PATH)
OLD, BOTH_NEW = ("old", "old"), (NEW, NEW)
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


def place(clone: Path) -> tuple[str, str, str]:
    return git(clone, "rev-parse", "HEAD"), git(clone, "status", "--porcelain"), code(clone)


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
    assert state(clone) == before and computer.versions == OLD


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
    assert git(clone, "rev-parse", "HEAD") == head and computer.versions == OLD and computer.left_over == []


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
    assert computer.versions == OLD and computer.left_over == []


def test_when_the_gui_fails_the_clone_has_not_moved(
    update: Ask, computer: Computer, clone: Path, github: GitHub
) -> None:
    github.files[f"{GUI}.tar.gz"] = packed("exit 1")
    before = code(clone), git(clone, "rev-parse", "HEAD")
    assert not update("install")["ok"]
    assert (code(clone), git(clone, "rev-parse", "HEAD")) == before
    assert computer.versions == OLD and computer.left_over == []


def test_a_look_writes_nothing_into_the_clone(update: Ask, clone: Path) -> None:
    before = {it: it.stat().st_mtime_ns for it in clone.rglob("*")}
    os.utime(clone / CODE)
    before[clone / CODE] = (clone / CODE).stat().st_mtime_ns
    update("check")
    assert {it: it.stat().st_mtime_ns for it in clone.rglob("*")} == before


@pytest.mark.parametrize("what", ["tools", "clone", "home"])
def test_folders_behind_links_work_too(
    update: Ask, computer: Computer, clone: Path, tmp_path: Path, what: str
) -> None:
    folder = {"tools": computer.tools, "clone": clone, "home": Path.home()}[what]
    drive = tmp_path / "drive"
    folder.rename(drive)
    folder.symlink_to(drive)
    assert update("install")["data"]["done"]
    assert computer.versions == BOTH_NEW and computer.left_over == []


def test_what_does_not_start_as_the_old_version_is_taken_back_before_the_clone_moves(
    update: Ask, computer: Computer, clone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = place(clone)
    monkeypatch.setattr(clones, "__version__", "0.0.1")
    monkeypatch.setattr(forward, "go", lambda step: pytest.fail("the clone moved"))
    assert "is not musicctl 0.0.1" in update("install")["error"]["message"]
    assert place(clone) == before and computer.versions == OLD and computer.left_over == []


def test_a_clone_that_does_not_start_as_the_new_version_goes_back_and_loses_nothing(
    update: Ask, computer: Computer, clone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before, go = place(clone), forward.go

    def and_then_it_is_broken(step: forward.Step) -> None:
        go(step)
        assert code(clone) != before[2]
        (clone / "mine").write_text("untracked")
        monkeypatch.setattr(clones.with_uv, "starts_as", broken)

    def broken(version: str) -> None:
        raise MusicctlError("ModuleNotFoundError")

    monkeypatch.setattr(forward, "go", and_then_it_is_broken)
    assert "ModuleNotFound" in update("install")["error"]["message"]
    (clone / "mine").unlink()
    assert place(clone) == before and computer.versions == OLD and computer.left_over == []


CUT_OFF = """#!/bin/sh
case " $* " in *" merge "*)
  cd '{clone}'
  echo 'a new file' > added; cp -r '{work}/more' more; printf 'the be' > more/file
  : > musicctl/__init__.py
  : > .git/index.lock
  {then}
  exit 1;;
esac
exec '{git}' "$@"
"""


def cut_off(computer: Computer, clone: Path, tmp_path: Path, then: str) -> None:
    """The release has two more files, and git writes one of them, and the beginning of the other."""
    work = tmp_path / "work"
    git(work, "reset", "-q", "--hard", f"v{NEW}")
    (work / "more").mkdir()
    (work / "added").write_text("a new file\n")
    (work / "more/file").write_text("the beginning\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "more")
    git(work, "tag", "-fam", NEW, f"v{NEW}")
    git(work, "push", "-qf", "origin", "main", f"v{NEW}")
    (computer.programs / "git").unlink()
    (computer.programs / "git").write_text(CUT_OFF.format(clone=clone, work=work, then=then, git=GIT))
    executable(computer.programs / "git")


def git_is_whole(computer: Computer) -> None:
    (computer.programs / "git").unlink()
    (computer.programs / "git").symlink_to(str(GIT))


def test_a_merge_that_fails_in_the_middle_leaves_nothing_in_the_clone(
    update: Ask, computer: Computer, clone: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forward, "running", lambda program: [])
    cut_off(computer, clone, tmp_path, "echo 'no space' >&2; echo mine > more/mine")
    before = git(clone, "rev-parse", "HEAD"), code(clone)
    assert "no space" in update("install")["error"]["message"]
    assert (git(clone, "rev-parse", "HEAD"), code(clone)) == before
    assert git(clone, "status", "--porcelain", "-uall") == "?? more/mine"
    git_is_whole(computer)
    assert update("install")["data"]["done"]


def test_a_merge_that_was_killed_with_musicctl_is_taken_back_at_the_next_start(
    update: Ask, computer: Computer, clone: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forward, "running", lambda program: [])
    cut_off(computer, clone, tmp_path, "exit 1")
    before = git(clone, "rev-parse", "HEAD"), code(clone)
    with monkeypatch.context() as killed:
        killed.setattr(swap, "_undo", lambda step: None)
        update("install")
    assert code(clone) == "" and (clone / "added").exists()
    git_is_whole(computer)
    text = (computer.environment / mark.MARK).read_text()
    (computer.environment / mark.MARK).write_text(
        re.sub('"process": "[^"]*"', '"process": "a 999999999 1"', text)
    )
    assert swap.repair()
    assert (git(clone, "rev-parse", "HEAD"), code(clone)) == before
    assert git(clone, "status", "--porcelain") == "" and not (clone / "more").exists()
    assert computer.versions == OLD and computer.left_over == []


def test_ctrl_c_does_not_reach_the_merge(
    update: Ask, computer: Computer, clone: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alone: dict[str, bool] = {}
    real = programs.jobs.run

    def noted(command: list[str], **options: Any) -> Any:
        alone.update(
            {word: bool(options["start_new_session"]) for word in ("merge", "fetch") if word in command}
        )
        return real(command, **options)

    monkeypatch.setattr(programs.jobs, "run", noted)
    update("install")
    assert alone == {"merge": True, "fetch": False}
