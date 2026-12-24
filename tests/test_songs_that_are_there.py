"""Which file of the library is the song that was asked for: another version never, the same song always. No network."""

from __future__ import annotations

import errno
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig
from musicctl.core.naming import file_stem, sanitize_filename
from musicctl.core.store import PlaylistStore
from musicctl.core.tag_writing import write_fields
from musicctl.download.local import TrackIndex, find_existing_in_tracks
from tests.conftest import silent
from tests.fake_downloaders import Downloaders, video
from tests.test_regressions import cli
from tests.test_sync_engine import FakeSource, files, remote, run

LONG = "\u6d77" * 90
"""270 bytes; a file system allows 255."""

OTHER = [
    ("Adele - Hello", "Adele", "Hello (Official Live Video)"),
    ("Adele - Hello", "Adele", "Hello (Official Remix)"),
    ("Adele - Hello", "Adele", "Hello (Audio, Acoustic)"),
    ("Adele - Hello", "Adele", "Hello (Official Instrumental)"),
    ("Adele - Hello", "Adele", "Hello [Official Karaoke Version]"),
    ("Adele - Hello", "Adele", "Hello (Live)"),
    ("Adele - Hello (Official Live Video)", "Adele", "Hello"),
    ("Adele - Hello (Official Live Video)", "Adele", "Hello (Official Remix)"),
    ("Adele - Hello (Live)", "Adele", "Hello (Acoustic)"),
    ("Adele - Hello", "Adele", "Hello ft. Guest (Remix)"),
    ("U2 One Tree Hill", "U2", "One"),
    ("Adele Hello Live", "Adele", "Hello"),
    ("Adele Hello", "Adele", "Hello (Official Live Video)"),
    ("One", "U2", "One"),
    ("Kesha - $$$", "Kesha", "!!!"),
    ("Kesha", "Kesha", "$$$"),
    (file_stem("Kesha", LONG), "Kesha", f"{LONG} II"),
    (f"Kesha - {LONG[:46]}", "Kesha", LONG),
]
SAME = [
    ("Adele - Hello", "Adele", "Hello (Official Video)"),
    ("Adele - Hello (Official Music Video) [HD]", "Adele", "Hello"),
    ("Adele - Hello", "Adele", "Hello (2011 Remaster)"),
    ("Adele - Hello", "Adele", "Hello (Remastered Version)"),
    ("Adele - Hello (Official Live Video)", "Adele", "Hello (Live)"),
    ("Adele - Hello (Live)", "Adele", "Hello (Official Live Video)"),
    ("Adele - Hello (Remix)", "Adele", "Hello (Official Remix)"),
    ("Juno Reed - Harbour", "Juno Reed", "Harbour (feat. Mia Lane)"),
    ("Juno Reed - Harbour", "Juno Reed", "Harbour (feat. Cover Drive)"),
    ("Juno Reed - Harbour ft. Cover Drive", "Juno Reed", "Harbour"),
    ("Live - Lightning Crashes", "Live", "Lightning Crashes"),
    ("Live - Lightning Crashes (Live)", "Live", "Lightning Crashes (Live)"),
    ("Juno Reed - Live and Learn", "Juno Reed", "Live and Learn"),
    ("U2 One", "U2", "One"),
    ("One U2", "U2", "One"),
    ("07 U2 One", "U2", "One"),
    ("07. U2_One (Official Video)", "U2", "One"),
    ("Beatles Help!", "The Beatles", "Help!"),
    ("Kesha - $$$", "Kesha", "$$$"),
    ("Kesha - ___", "Kesha", "???"),
    (file_stem("Kesha", LONG), "Kesha", LONG),
    (file_stem(LONG, "One"), LONG, "One"),
    ("99 Luftballons", "", "99 Luftballons"),
]


@pytest.mark.parametrize(("stem", "artist", "title"), OTHER)
def test_another_version_or_song_is_not_taken(tmp_path: Path, stem: str, artist: str, title: str) -> None:
    (tmp_path / f"{stem}.mp3").touch()
    assert find_existing_in_tracks(tmp_path, artist, title) is None
    assert TrackIndex([f"{stem}.mp3"]).find(artist, title) is None


@pytest.mark.parametrize(("stem", "artist", "title"), SAME)
def test_the_song_is_found(tmp_path: Path, stem: str, artist: str, title: str) -> None:
    (tmp_path / f"{stem}.mp3").touch()
    assert find_existing_in_tracks(tmp_path, artist, title) == tmp_path / f"{stem}.mp3"
    assert TrackIndex([f"{stem}.mp3"]).find(artist, title) == f"{stem}.mp3"


def test_sync_takes_the_file_with_the_shorter_name(cfg: MusicConfig) -> None:
    (cfg.tracks_dir / "Juno Reed - Harbour.mp3").write_bytes(b"x")
    source = FakeSource([remote("Harbour (feat. Mia Lane)", "Juno Reed", "Mix", 1)])
    run(cfg, source)
    assert source.downloaded == [] and files(cfg, "Mix") == ["Juno Reed - Harbour.mp3"]


def test_sync_keeps_titles_of_signs_apart(cfg: MusicConfig) -> None:
    source = FakeSource([remote("$$$", "Kesha", "Mix", 1), remote("!!!", "Kesha", "Mix", 2)])
    for _again in range(2):
        run(cfg, source)
        assert files(cfg, "Mix") == ["Kesha - $$$.mp3", "Kesha - !!!.mp3"]
    assert len(source.downloaded) == 2


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    fake = Downloaders(tmp_path / "bin", monkeypatch)
    fake.set(youtube=[video("one", LONG, "Juno Reed")], broken=("spotdl",))
    return fake


LINK = "https://music.youtube.com/watch?v=one00000000"


def add(cfg: MusicConfig, *words: str) -> int:
    try:
        return cli(cfg, "add", *words, "--no-refresh")
    except SystemExit as exc:
        return int(exc.code or 0)


@pytest.mark.parametrize("words", [("-p", "Mix", "--at", "abc"), ("-p", LONG)], ids=["place", "long name"])
def test_what_cannot_work_is_said_before_the_download(
    cfg: MusicConfig, web: Downloaders, capsys: pytest.CaptureFixture[str], words: tuple[str, ...]
) -> None:
    assert add(cfg, LINK, *words) == 2
    said = capsys.readouterr().err
    assert ("Invalid position" in said or "too long" in said) and "Traceback" not in said
    assert web.calls() == []


def test_a_row_with_a_place_that_is_none(cfg: MusicConfig, web: Downloaders, tmp_path: Path) -> None:
    rows = tmp_path / "rows.csv"
    rows.write_text(f"url,position\n{LINK},abc\n", encoding="utf-8")
    assert cli(cfg, "batch", str(rows), "-p", "Mix", "--no-refresh") == 1
    assert web.calls() == []


@pytest.mark.parametrize("names", [(), ("--artist", LONG, "--title", LONG)], ids=["of the video", "given"])
def test_a_long_title_is_cut_and_found_again(
    cfg: MusicConfig, web: Downloaders, names: tuple[str, ...]
) -> None:
    assert add(cfg, LINK, *names, "-p", "Mix") == 0
    [entry] = PlaylistStore(cfg).load("Mix")
    assert len(entry.filename.encode()) <= 235 and (cfg.tracks_dir / entry.filename).is_file()
    assert find_existing_in_tracks(cfg.tracks_dir, LONG if names else "Juno Reed", LONG) is not None


def test_long_titles_that_begin_alike_stay_apart(cfg: MusicConfig, web: Downloaders) -> None:
    web.set(youtube=[video("one", f"{LONG} I", "Juno Reed"), video("two", f"{LONG} II", "Juno Reed")])
    for link in (LINK, LINK.replace("one", "two")):
        assert add(cfg, link, "-p", "Mix") == 0
    entries = PlaylistStore(cfg).load("Mix")
    assert [entry.label for entry in entries] == [f"Juno Reed - {LONG} I", f"Juno Reed - {LONG} II"]
    assert len({entry.filename for entry in entries}) == 2


def test_a_song_that_cannot_be_renamed_keeps_its_name(
    cfg: MusicConfig, web: Downloaders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows, a virus scanner may hold a new file."""
    own = f"{file_stem('Juno Reed', LONG)}.mp3"

    def unless_held(rename: Callable[..., None]) -> Callable[..., None]:
        def held(source: Path, target: Path, **options: Any) -> None:
            if Path(target).name == own:
                raise PermissionError(errno.EACCES, "It is held", str(target))
            rename(source, target, **options)

        return held

    for name in ("rename", "replace"):
        monkeypatch.setattr(os, name, unless_held(getattr(os, name)))
    assert add(cfg, LINK, "-p", "Mix") == 0
    [entry] = PlaylistStore(cfg).load("Mix")
    assert entry.filename != own and entry.label == f"Juno Reed - {LONG}"
    assert (cfg.tracks_dir / entry.filename).is_file()


def test_a_playlist_that_is_there_may_have_a_long_name(cfg: MusicConfig, web: Downloaders) -> None:
    name = LONG[:70]
    PlaylistStore(cfg).save(name, [])
    assert add(cfg, LINK, "-p", name) == 0


def test_the_library_keeps_titles_of_signs_apart(cfg: MusicConfig, tmp_path: Path) -> None:
    folder = tmp_path / "new"
    folder.mkdir()
    for number, title in enumerate(("$$$", "!!!")):
        silent(folder / f"{number}.mp3", 1 + number)
        write_fields(folder / f"{number}.mp3", {"artist": ["Kesha"], "title": [title]})
    assert cli(cfg, "library", "add", str(folder)) == 0
    assert {path.name for path in cfg.tracks_dir.iterdir()} >= {"Kesha - $$$.mp3", "Kesha - !!!.mp3"}


def test_a_name_that_fits_is_not_cut() -> None:
    title = "x" * 140
    assert file_stem("Juno Reed", title) == f"Juno Reed - {title}"
    assert sanitize_filename(LONG) == LONG
