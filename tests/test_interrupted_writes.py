"""A write that is cut off leaves the song, and what nobody can make again, as it was."""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3, TIT2, TPE1

from musicctl.app import open_app
from musicctl.backup import create, create_backup
from musicctl.core import secrets
from musicctl.core.config import MusicConfig
from musicctl.core.manifest import pin_track
from musicctl.core.snapshots import Snapshots
from musicctl.core.tag_writing import write_cover, write_fields
from musicctl.errors import MusicctlError
from musicctl.lyrics.files import write as write_lyrics
from musicctl.lyrics.lrc import LyricLine
from musicctl.ops.config_file import rewrite
from musicctl.ops.trash import discard
from musicctl.platform import writing
from musicctl.settings.secrets import save
from musicctl.smart.tags import read_tags
from musicctl.tagging import genres
from musicctl.tagging.fill import TagRun

SOUND = b"\xff\xfb\x90\x00" + b"sound" * 2000
JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 100


@pytest.fixture
def song(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> Path:
    """With tags that have no room for more, so that the sound has to move."""
    monkeypatch.setattr(genres, "lookup", lambda *_: ["pop"])
    path = cfg.tracks_dir / "Alpha - One.mp3"
    path.write_bytes(SOUND)
    tags = ID3()
    tags.add(TIT2(encoding=3, text="One"))
    tags.add(TPE1(encoding=3, text="Alpha"))
    tags.save(path, padding=lambda _: 0)
    return path


def _with_run(write: Callable[[Path], None], cfg: MusicConfig, song: Path) -> None:
    run = TagRun(cfg, [song])
    run.write(song, "x", write)
    assert run.report.failed == 0


WRITERS: dict[str, Callable[[MusicConfig, Path], object]] = {
    "genres": lambda cfg, song: genres.tag_genres(cfg, files=[song]),
    "names": partial(_with_run, partial(write_fields, fields={"title": ["Uno"]})),
    "cover": partial(_with_run, partial(write_cover, image=JPEG)),
    "lyrics": lambda cfg, song: write_lyrics(song, [LyricLine(1000, "Hi")], cfg.playlists_dir),
}
every_writer = pytest.mark.parametrize("write", WRITERS.values(), ids=WRITERS)


@every_writer
def test_an_interrupted_write_leaves_the_song_as_it_was(
    cfg: MusicConfig,
    song: Path,
    monkeypatch: pytest.MonkeyPatch,
    write: Callable[[MusicConfig, Path], object],
) -> None:
    before, there = song.read_bytes(), {file.name for file in cfg.tracks_dir.iterdir()}

    def cut_off(tags: ID3, file: Any, *_: object, **__: object) -> None:
        Path(getattr(file, "filename", file)).write_bytes(before[: len(before) // 2])
        raise KeyboardInterrupt

    with monkeypatch.context() as interrupted, pytest.raises(KeyboardInterrupt):
        interrupted.setattr(ID3, "save", cut_off)
        write(cfg, song)
    assert song.read_bytes() == before
    assert {file.name for file in cfg.tracks_dir.iterdir()} - there <= {"Alpha - One.lrc"}


@every_writer
def test_the_folders_of_playlists_get_the_new_file_and_the_original_elsewhere_does_not(
    cfg: MusicConfig, tmp_path: Path, song: Path, write: Callable[[MusicConfig, Path], object]
) -> None:
    before, added = song.read_bytes(), song.stat().st_mtime_ns
    links = [cfg.playlists_dir / "Mix" / song.name, cfg.playlists_dir / "Gym" / f"002 - {song.name}"]
    original = tmp_path / "Albums" / "one.mp3"
    for link in (*links, original):
        link.parent.mkdir()
        os.link(song, link)
    write(cfg, song)
    assert song.read_bytes() != before and song.read_bytes().endswith(SOUND)
    assert all(link.samefile(song) for link in links)
    assert original.read_bytes() == before
    assert song.stat().st_mtime_ns == added + 1_000_000


def test_a_failed_write_names_the_song(cfg: MusicConfig, song: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object, **__: object) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr(ID3, "save", full)
    with pytest.raises(MusicctlError, match=r"Alpha - One\.mp3: No space left") as failed:
        write_lyrics(song, [LyricLine(1000, "Hi")], cfg.playlists_dir)
    assert ".part" not in str(failed.value)
    assert read_tags(song).title == "One"


LASTING: dict[str, Callable[[MusicConfig], object]] = {
    "backup": lambda cfg: create_backup(cfg, cfg.state_dir / "all.zip"),
    "snapshot": lambda cfg: Snapshots(cfg.state_dir).take("Mix", "#EXTM3U\n", []),
    "trash": lambda cfg: discard(cfg.state_dir, cfg.tracks_dir, [], "duplicates"),
    "config": lambda cfg: rewrite(
        cfg, cfg.path or Path(), lambda text: text + "\n[plugins]\nenabled = true\n"
    ),
    "secrets": lambda cfg: save(cfg, "listenbrainz.token", cfg.state_dir.name),
    "pins": lambda cfg: pin_track(cfg.state_dir, "Mix", "a.mp3", "A", 1),
    "playlist": lambda cfg: open_app(cfg).store.write("Mix", []),
}


FOR_GOOD = ("config.toml", "secrets.toml", "local_additions.json", "Mix.m3u8", "contents.json", "all.zip")


@pytest.mark.parametrize("write", LASTING.values(), ids=LASTING)
def test_what_cannot_be_made_again_is_on_the_drive_before_it_gets_its_name(
    cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write: Callable[[MusicConfig], object]
) -> None:
    """After a power cut, a file could have its new name and nothing in it."""
    monkeypatch.setattr(secrets, "SECRETS_PATH", tmp_path / "secrets.toml")
    settled: set[int] = set()
    given: list[bool] = []
    fsync, replace = os.fsync, writing.replace

    def note_fsync(descriptor: int) -> None:
        settled.add(os.fstat(descriptor).st_ino)
        fsync(descriptor)

    def note_replace(source: Path, target: Path) -> None:
        if target.name in FOR_GOOD or (target.suffix == ".m3u8" and target.stem != "Mix"):
            given.append(source.stat().st_ino in settled)
        replace(source, target)

    monkeypatch.setattr(os, "fsync", note_fsync)
    monkeypatch.setattr(writing, "replace", note_replace)
    monkeypatch.setattr(create, "replace", note_replace)
    write(cfg)
    assert given and all(given)
