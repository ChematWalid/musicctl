"""What was read of the library's tags is kept: when reading is interrupted, and when two programs read."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from musicctl.core.jobs import Job, JobCancelled, report
from musicctl.smart import tags as tags_mod
from musicctl.smart.tags import CACHE_FILENAME, TagCache, Tags

SONGS = [f"{number}.mp3" for number in range(8)]


@pytest.fixture
def songs(tmp_path: Path) -> Path:
    """A folder of files that only `read` can read."""
    folder = tmp_path / "Tracks"
    folder.mkdir()
    for name in SONGS:
        (folder / name).write_bytes(b"x")
    return folder


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the files that are read, in order."""
    names: list[str] = []

    def fake(path: Path) -> Tags:
        names.append(path.name)
        return Tags(title=path.stem, mtime=path.stat().st_mtime)

    monkeypatch.setattr(tags_mod, "read_tags", fake)
    return names


def stored(state: Path) -> set[str]:
    path = state / CACHE_FILENAME
    return set(json.loads(path.read_text())) if path.is_file() else set()


@pytest.mark.parametrize("why", [KeyboardInterrupt, JobCancelled, RuntimeError])
def test_an_interrupted_scan_goes_on_where_it_was(
    tmp_path: Path, songs: Path, read: list[str], why: type[BaseException]
) -> None:
    def stop(done: int, total: int, message: str) -> None:
        if done == 3:
            raise why("enough")

    with pytest.raises(why):
        TagCache(tmp_path).scan(songs, stop)
    first = list(read)
    assert len(first) == 3
    assert set(TagCache(tmp_path).scan(songs)) == set(SONGS)
    assert sorted(read) == SONGS, "each file is read once"


def test_a_cancelled_job_keeps_what_it_read(tmp_path: Path, songs: Path, read: list[str]) -> None:
    job = Job(on_progress=lambda done, total, detail: job.cancel() if done == 3 else None)
    with job.active(), pytest.raises(JobCancelled):
        TagCache(tmp_path).scan(songs, report)
    assert stored(tmp_path) == set(read) and len(read) == 4


def test_it_is_saved_while_it_reads(
    tmp_path: Path, songs: Path, read: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A program that is killed cannot save anything."""
    kept: list[int] = []
    now = 0.0

    def clock() -> float:
        return now

    def second(done: int, total: int, message: str) -> None:
        nonlocal now
        now += 1
        kept.append(len(stored(tmp_path)))

    monkeypatch.setattr(tags_mod, "monotonic", clock)
    monkeypatch.setattr(tags_mod, "SAVE_SECONDS", 3)
    TagCache(tmp_path).scan(songs, second)
    assert kept == [0, 0, 0, 3, 3, 3, 6, 6]
    assert stored(tmp_path) == set(SONGS)


def test_programs_that_read_at_once_keep_the_work_of_each_other(
    tmp_path: Path, songs: Path, read: list[str]
) -> None:
    """All of them start with nothing."""
    caches = [TagCache(tmp_path) for _ in SONGS]

    def work(cache: TagCache, name: str) -> None:
        cache.get(songs / name)
        cache.save()

    with ThreadPoolExecutor(len(SONGS)) as threads:
        list(threads.map(work, caches, SONGS))
    assert stored(tmp_path) == set(SONGS)
    caches[0].save()
    TagCache(tmp_path).scan(songs)
    assert len(read) == len(SONGS)


def test_what_another_program_read_is_not_read_again(tmp_path: Path, songs: Path, read: list[str]) -> None:
    mine, other = TagCache(tmp_path), TagCache(tmp_path)
    other.scan(songs)
    mine.get(songs / SONGS[0])
    mine.save()
    read.clear()
    mine.scan(songs)
    assert read == []


def test_own_reading_wins_and_deleted_files_stay_away(tmp_path: Path, songs: Path, read: list[str]) -> None:
    """One is made older, so that it is read again."""
    TagCache(tmp_path).scan(songs)
    cache = TagCache(tmp_path)
    old = cache.entries[SONGS[1]]
    (songs / SONGS[0]).unlink()
    changed = json.loads((tmp_path / CACHE_FILENAME).read_text())
    changed[SONGS[1]] |= {"title": "outdated", "mtime": 1.0}
    (tmp_path / CACHE_FILENAME).write_text(json.dumps(changed))
    cache.entries[SONGS[1]] = replace(old, mtime=0.0)
    cache.scan(songs)
    after = TagCache(tmp_path).entries
    assert set(after) == set(SONGS[1:]) and after[SONGS[1]].title == "1"


def test_a_broken_file_is_replaced(tmp_path: Path, songs: Path, read: list[str]) -> None:
    cache = TagCache(tmp_path)
    (tmp_path / CACHE_FILENAME).write_text('{"0.mp3": {"art')
    cache.scan(songs)
    assert stored(tmp_path) == set(SONGS)


def test_a_library_that_is_not_mounted_costs_nothing(tmp_path: Path, songs: Path, read: list[str]) -> None:
    TagCache(tmp_path).scan(songs)
    assert TagCache(tmp_path).scan(tmp_path / "Elsewhere") == {}
    assert stored(tmp_path) == set(SONGS)
