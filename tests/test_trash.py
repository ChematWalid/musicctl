"""Songs in the trash: whatever breaks off or fails, each file is in the library or in the trash, whole."""

from __future__ import annotations

import errno
import json
import os
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

import pytest

from musicctl.core import copying, stamps
from musicctl.ops import trash
from musicctl.ops.trash import CONTENTS, Batch, batches, discard, put_back

TIDE, HARBOUR, SHARED = "Juno Reed - Tide.mp3", "Mira Vale - Harbour.mp3", "Mira Vale - Harbour.flac"
FILES = {
    TIDE: b"tide",
    "Juno Reed - Tide.lrc": b"[00:01.00]la",
    "Juno Reed - Tide.words.lrc": b"[00:01.00]<00:01.00>la",
    HARBOUR: b"harbour",
    "Mira Vale - Harbour.lrc": b"[00:02.00]lo",
}


class PowerCutError(BaseException):
    """The computer is off: nobody can handle it."""


@pytest.fixture
def songs(tmp_path: Path) -> Path:
    folder = tmp_path / "Tracks"
    folder.mkdir()
    for name, content in FILES.items():
        (folder / name).write_bytes(content)
        os.utime(folder / name, (1000, 1000))
    return folder


@pytest.fixture(params=["one drive", "two drives"])
def carry(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    """Both ways to move a file. The second drive is made up: `Path.stat` tells another one for the trash."""
    if request.param == "two drives":
        real = Path.stat

        def stat(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            found = real(self, follow_symlinks=follow_symlinks)
            if "trash" not in self.parts:
                return found
            fields = list(found)
            fields[2] = found.st_dev + 1
            return os.stat_result(
                fields, {"st_mtime_ns": found.st_mtime_ns, "st_atime_ns": found.st_atime_ns}
            )

        monkeypatch.setattr(Path, "stat", stat)
    return str(request.param)


def content(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.name != CONTENTS} if folder.is_dir() else {}


def everything(tmp_path: Path, songs: Path) -> dict[str, bytes]:
    found = content(songs)
    for folder in (tmp_path / "trash").iterdir():
        found |= content(folder)
    return found


def only(state_dir: Path) -> Batch:
    [batch] = batches(state_dir)
    return batch


def test_there_and_back(tmp_path: Path, songs: Path, carry: str) -> None:
    batch, failed = discard(tmp_path, songs, [TIDE], "day", "Monday")
    assert not failed and set(content(songs)) == {HARBOUR, "Mira Vale - Harbour.lrc"}
    assert batch == only(tmp_path) and batch.playlist == "Monday" and batch.songs == (TIDE,)
    assert content(batch.folder) == {name: FILES[name] for name in FILES if name.startswith("Juno")}
    assert sorted(put_back(batch, songs).back) == sorted(name for name in FILES if name.startswith("Juno"))
    assert content(songs) == FILES and (songs / TIDE).stat().st_mtime == 1000
    assert not list(batches(tmp_path)) and not batch.folder.exists()


def test_two_batches_of_one_moment(tmp_path: Path, songs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class StoppedClock(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return datetime(2026, 1, 1, tzinfo=UTC)

    monkeypatch.setattr(stamps, "datetime", StoppedClock)
    first, second = (discard(tmp_path, songs, [song], "day")[0] for song in (TIDE, HARBOUR))
    assert [batch.folder for batch in batches(tmp_path)] == [second.folder, first.folder]


def test_lyrics_that_another_song_has_stay(tmp_path: Path, songs: Path) -> None:
    (songs / SHARED).write_bytes(b"flac")
    discard(tmp_path, songs, [HARBOUR], "day")
    assert (songs / "Mira Vale - Harbour.lrc").is_file()
    batch, _ = discard(tmp_path, songs, [SHARED], "day")
    assert "Mira Vale - Harbour.lrc" in batch.files and not (songs / "Mira Vale - Harbour.lrc").exists()


def test_two_songs_with_one_file_of_lyrics_that_go_together(tmp_path: Path, songs: Path) -> None:
    (songs / SHARED).write_bytes(b"flac")
    batch, failed = discard(tmp_path, songs, [HARBOUR, SHARED], "day")
    assert not failed and set(batch.files) == {HARBOUR, SHARED, "Mira Vale - Harbour.lrc"}
    assert set(content(batch.folder)) == set(batch.files)


@pytest.mark.parametrize("moment", range(8))
def test_a_run_that_breaks_off(
    tmp_path: Path, songs: Path, carry: str, moment: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = [moment]

    def cut(work: Callable[..., None]) -> Callable[..., None]:
        def run(*args: object, **options: object) -> None:
            if left[0] == 0:
                raise PowerCutError
            left[0] -= 1
            work(*args, **options)

        return run

    with monkeypatch.context() as patched:
        for name in ("replace", "remove"):
            patched.setattr(trash, name, cut(getattr(trash, name)))
        with suppress(PowerCutError):
            discard(tmp_path, songs, [TIDE, HARBOUR], "day")
        assert everything(tmp_path, songs) == FILES
        left[0] = moment
        try:
            put_back(only(tmp_path), songs)
        except PowerCutError:
            assert everything(tmp_path, songs) == FILES
    for batch in batches(tmp_path):
        assert not put_back(batch, songs).taken
    assert content(songs) == FILES and not list(batches(tmp_path))


def test_a_run_that_breaks_off_after_its_list(
    tmp_path: Path, songs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def off(*args: object) -> None:
        raise PowerCutError

    with monkeypatch.context() as patched:
        patched.setattr(trash, "_carry", off)
        with pytest.raises(PowerCutError):
            discard(tmp_path, songs, [TIDE], "day")
    assert only(tmp_path).songs == (TIDE,) and content(songs) == FILES
    assert put_back(only(tmp_path), songs).back == [] and not list(batches(tmp_path))


def test_a_full_drive(
    tmp_path: Path, songs: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def full(source: Path, target: Path) -> copying.Stamp:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(trash, "copy", full)
    monkeypatch.setattr(trash, "replace", full)
    batch, failed = discard(tmp_path, songs, [TIDE, HARBOUR], "day")
    assert failed == [TIDE, HARBOUR] and content(songs) == FILES and content(batch.folder) == {}
    assert "No space left" in caplog.text


def test_a_song_that_another_program_has_open(
    tmp_path: Path, songs: Path, carry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("replace", "remove"):
        work = getattr(trash, name)

        def busy(path: Path, *args: object, work: Callable[..., None] = work, **options: object) -> None:
            if path == songs / TIDE:
                raise PermissionError(errno.EACCES, "in use")
            work(path, *args, **options)

        monkeypatch.setattr(trash, name, busy)
    batch, failed = discard(tmp_path, songs, [TIDE, HARBOUR], "day")
    assert failed == [TIDE] and TIDE not in content(batch.folder)
    assert (songs / TIDE).is_file() and (songs / "Juno Reed - Tide.lrc").is_file()
    assert everything(tmp_path, songs) == FILES


def test_a_file_that_took_the_name_stays(tmp_path: Path, songs: Path) -> None:
    batch, _ = discard(tmp_path, songs, [TIDE], "day")
    (songs / TIDE).write_bytes(b"another one")
    done = put_back(batch, songs)
    assert done.taken == [TIDE] and (songs / TIDE).read_bytes() == b"another one"
    assert content(only(tmp_path).folder) == {TIDE: b"tide"}


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "[]",
        '{"reason": "day"}',
        json.dumps({"reason": "day", "playlist": "", "songs": [], "files": ["../../config.toml"]}),
    ],
)
def test_a_list_that_means_nothing_is_left_alone(tmp_path: Path, songs: Path, text: str) -> None:
    batch, _ = discard(tmp_path, songs, [TIDE], "day")
    (batch.folder / CONTENTS).write_text(text, encoding="utf-8")
    assert not list(batches(tmp_path)) and (batch.folder / TIDE).is_file()


def test_folders_from_before_there_were_lists_are_left_alone(tmp_path: Path) -> None:
    old = tmp_path / "trash" / "20261201T101010000000Z"
    old.mkdir(parents=True)
    (old / TIDE).write_bytes(b"tide")
    assert not list(batches(tmp_path)) and (old / TIDE).is_file()


@pytest.mark.parametrize("carry", ["two drives"], indirect=True)
def test_a_copy_that_is_gone_again_takes_no_original(
    tmp_path: Path, songs: Path, carry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = content(songs)

    def lose(source: Path, target: Path) -> tuple[int, int]:
        return source.stat().st_size, 0

    monkeypatch.setattr(trash, "copy", lose)
    trash.discard(tmp_path / "state", songs, [next(iter(before))], "test")
    assert content(songs) == before
