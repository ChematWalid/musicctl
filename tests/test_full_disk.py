"""The disk is full: it is told in one sentence, and the trash can be emptied, by the user only."""

from __future__ import annotations

import errno
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.store import PlaylistStore
from musicctl.download import resolver
from musicctl.download.reasons import look_for_full_disk
from musicctl.errors import DownloadError, FullDiskError, MusicctlError
from musicctl.ops.trash import batches, discard

type Run = Callable[..., tuple[int, str, str]]

ONE, TWO = "Alpha - One.mp3", "Beta - Two.mp3"


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command; returns its exit code and what it printed."""

    def call(*args: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(["-c", str(sandbox / "config.toml"), *args])
        return code, *capsys.readouterr()

    return call


@pytest.fixture
def trash(cfg: MusicConfig) -> int:
    """Two songs in the trash; how many bytes they are."""
    size = sum((cfg.tracks_dir / name).stat().st_size for name in (ONE, TWO))
    discard(cfg.state_dir, cfg.tracks_dir, [ONE], "duplicates")
    discard(cfg.state_dir, cfg.tracks_dir, [TWO], "day", "Monday Recommendation")
    return size


def wrapped(*_: object, **__: object) -> None:
    try:
        raise OSError(errno.ENOSPC, "No space left on device", "Mix.m3u8")
    except OSError as exc:
        raise MusicctlError("Mix cannot be written.") from exc


def bare(*_: object, **__: object) -> None:
    raise OSError(errno.ENOSPC, "No space left on device", "Mix.m3u8")


@pytest.mark.parametrize(("write", "said"), [(bare, "The disk is full"), (wrapped, "cannot be written")])
def test_the_error_leads_to_what_takes_the_space(
    run: Run, monkeypatch: pytest.MonkeyPatch, write: Callable[..., None], said: str
) -> None:
    monkeypatch.setattr(PlaylistStore, "save", write)
    error = json.loads(run("--json", "playlist", "create", "Mix")[1])["error"]
    assert error["action"] == "full_disk" and said in error["message"] and "Mix" in error["message"]
    [entry, *_] = json.loads(run("--json", "activity")[1])["data"]
    assert entry["action"] == "full_disk"


def test_another_error_of_the_disk_does_not(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied", "Mix.m3u8")

    monkeypatch.setattr(PlaylistStore, "save", refuse)
    assert json.loads(run("--json", "playlist", "create", "Mix")[1])["error"]["action"] == ""


@pytest.mark.parametrize(
    "printed",
    [
        "ERROR: unable to write data: [Errno 28] No space left on device",
        "Error writing trailer of a.mp3: No space left on device",
        "OSError: [WinError 112] There is not enough space on the disk: 'a.mp3'",
    ],
)
def test_a_program_that_finds_the_disk_full(printed: str) -> None:
    with pytest.raises(FullDiskError) as found:
        look_for_full_disk(f"[download] 40%\n{printed}\n")
    assert found.value.action == "full_disk" and not isinstance(found.value, DownloadError)
    look_for_full_disk("ERROR: video unavailable\nNo Space Left - On Device Songs")


def test_no_other_search_with_a_full_disk(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object, **__: object) -> None:
        raise FullDiskError

    def never(*_: object, **__: object) -> None:
        raise AssertionError("searched again")

    monkeypatch.setattr(resolver, "download_via_spotdl", full)
    monkeypatch.setattr(resolver, "download_same_song", never)
    with pytest.raises(FullDiskError):
        resolver.resolve_and_download(cfg, artist="Juno Park", title="Tide")


def test_the_library_tells_what_the_trash_takes(run: Run, cfg: MusicConfig, trash: int) -> None:
    found = json.loads(run("--json", "library")[1])["data"]["trash"]
    assert found == {
        "folder": str(cfg.state_dir / "trash"), "songs": 2, "size": trash, "same_disk": True
    }  # fmt: skip
    assert "Trash" in run("library")[1]


def test_it_is_emptied_for_good_and_a_dry_run_only_says_so(run: Run, cfg: MusicConfig, trash: int) -> None:
    answer = json.loads(run("--json", "-n", "library", "empty-trash")[1])["data"]
    assert answer == {"songs": [ONE, TWO], "size": trash, "failed": []}
    assert len(list(batches(cfg.state_dir))) == 2
    before = {path.name for path in cfg.tracks_dir.iterdir()}
    assert run("library", "empty-trash")[0] == 0
    assert not list(batches(cfg.state_dir))
    assert {path.name for path in cfg.tracks_dir.iterdir()} == before
    assert json.loads(run("--json", "library", "empty-trash")[1])["data"]["songs"] == []


@pytest.mark.parametrize(("said", "left"), [("n", 2), ("y", 0)])
def test_a_terminal_asks(
    run: Run, cfg: MusicConfig, trash: int, monkeypatch: pytest.MonkeyPatch, said: str, left: int
) -> None:
    asked: list[str] = []
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda text: asked.append(text) or said)
    run("library", "empty-trash")
    assert "2 songs" in asked[0] and len(list(batches(cfg.state_dir))) == left


def test_a_folder_that_musicctl_does_not_know_stays(run: Run, cfg: MusicConfig, trash: int) -> None:
    other = cfg.state_dir / "trash" / "mine"
    other.mkdir()
    (other / "song.mp3").write_bytes(b"mine")
    assert run("library", "empty-trash")[0] == 0
    assert (other / "song.mp3").read_bytes() == b"mine"
