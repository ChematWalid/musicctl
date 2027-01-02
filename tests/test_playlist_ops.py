"""Tests for the playlist store, codecs, positions and operations."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from tarab.app import open_app
from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.models import PlaylistEntry, TrackResult
from tarab.core.positions import resolve_insert_index
from tarab.core.store import PlaylistStore
from tarab.formats.m3u import M3U
from tarab.ops.edit import add_track
from tarab.ops.transform import SliceSpec, slice_into


@pytest.fixture
def store(cfg: MusicConfig) -> PlaylistStore:
    """Store wired with the enabled sinks, exactly as the CLI builds it."""
    return open_app(cfg).store


def _track(cfg: MusicConfig, stem: str, duration: int = 100) -> TrackResult:
    return TrackResult(path=cfg.tracks_dir / f"{stem}.mp3", label=stem, duration=duration)


def _files(store: PlaylistStore, name: str) -> list[str]:
    return [e.filename for e in store.load(name)]


def test_m3u_roundtrip_is_atomic_and_lossless(store: PlaylistStore) -> None:
    entries = [PlaylistEntry(120, "Alpha - One", "../Tracks/Alpha - One.mp3")]
    store.write("Mix", entries)
    assert M3U.read(store.index_path("Mix")) == entries
    assert not list(store.root.glob(".*.tmp"))


@pytest.mark.parametrize(
    ("position", "length", "expected"),
    [("start", 5, 0), ("end", 5, 5), ("3", 5, 2), ("-1", 5, 5), ("-2", 5, 4), (99, 5, 5), (1, 5, 0)],
)
def test_resolve_insert_index(position: str | int, length: int, expected: int) -> None:
    assert resolve_insert_index(position, length) == expected


def test_resolve_insert_index_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        resolve_insert_index("middle", 3)


def test_add_creates_hardlink_m3u8_mpd_and_pin(cfg: MusicConfig, store: PlaylistStore) -> None:
    assert add_track(store, "Liked", _track(cfg, "Alpha - One"), position="end") == ("added", 1)
    link = store.folder("Liked") / "Alpha - One.mp3"
    assert link.stat().st_ino == (cfg.tracks_dir / "Alpha - One.mp3").stat().st_ino
    assert _files(store, "Liked") == ["Alpha - One.mp3"]
    assert cfg.mpd_playlists_dir is not None
    assert (cfg.mpd_playlists_dir / "Liked.m3u").read_text().splitlines()[-1] == "Alpha - One.mp3"
    assert (cfg.state_dir / "local_additions.json").is_file()


def test_a_song_has_one_numbered_link_wherever_others_are_added(cfg: MusicConfig) -> None:
    store = PlaylistStore(replace(cfg, playlist_numbering=True))
    for stem in ("Alpha - One", "Beta - Two", "Gamma - Three"):
        add_track(store, "Mix", _track(cfg, stem), position="start")
    links = ["001 - Gamma - Three.mp3", "002 - Beta - Two.mp3", "003 - Alpha - One.mp3"]
    assert sorted(link.name for link in store.links("Mix")) == links


def test_add_duplicate_skip_and_move(cfg: MusicConfig, store: PlaylistStore) -> None:
    for stem in ("Alpha - One", "Beta - Two"):
        add_track(store, "Liked", _track(cfg, stem), pin=False, position="end")
    assert add_track(store, "Liked", _track(cfg, "Alpha - One"), pin=False, position="end")[0] == "skipped"
    assert add_track(
        store, "Liked", _track(cfg, "Alpha - One"), on_duplicate="move", pin=False, position="end"
    ) == (
        "moved",
        2,
    )
    assert _files(store, "Liked") == ["Beta - Two.mp3", "Alpha - One.mp3"]


def test_playlist_names_resolve_case_insensitively(cfg: MusicConfig, store: PlaylistStore) -> None:
    add_track(store, "Liked", _track(cfg, "Alpha - One"), pin=False, position="end")
    assert store.resolve("liked") == "Liked"
    assert store.resolve("New/Name") == "New_Name"


def test_slice_exclude_matches_case_insensitively(cfg: MusicConfig, store: PlaylistStore) -> None:
    for stem in ("Alpha - One", "Beta - Two", "Gamma - Three"):
        add_track(store, "Liked", _track(cfg, stem), pin=False, position="end")
    add_track(store, "Old", _track(cfg, "Beta - Two"), pin=False, position="end")
    slice_into(open_app(cfg), "liked", "Fresh", SliceSpec(exclude=("old",)), pin=False)
    assert _files(store, "Fresh") == ["Alpha - One.mp3", "Gamma - Three.mp3"]


def test_slice_into_existing_playlist_keeps_its_casing(cfg: MusicConfig, store: PlaylistStore) -> None:
    add_track(store, "Chill", _track(cfg, "Alpha - One"), pin=False, position="end")
    add_track(store, "Liked", _track(cfg, "Beta - Two"), pin=False, position="end")
    slice_into(open_app(cfg), "Liked", "chill", SliceSpec(), pin=False)
    assert store.names() == ["Chill", "Liked"]
    assert os.listdir(store.folder("Chill")) == ["Beta - Two.mp3"]


OWN = "My recording.mp3"


@pytest.fixture
def gym(cfg: MusicConfig, store: PlaylistStore) -> Path:
    """The folder of a playlist with all four songs, into which the user put a recording and notes."""
    for stem in ("Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four"):
        add_track(store, "Gym", _track(cfg, stem), pin=False, position="end")
    folder = store.folder("Gym")
    (folder / OWN).write_bytes(b"mine")
    (folder / "notes.txt").write_text("mine")
    return folder


def _names(folder: Path) -> list[str]:
    return sorted(file.name for file in folder.iterdir())


@pytest.mark.parametrize(
    "change",
    [
        ("remove", "Gym", "Beta - Two.mp3"),
        ("playlist", "sort", "Gym", "title"),
        ("playlist", "delete", "Gym"),
        ("doctor", "--fix", "--only", "playlist-links"),
    ],
    ids=" ".join,
)
def test_the_users_own_files_in_the_folder_of_a_playlist_stay(
    cfg: MusicConfig, gym: Path, change: tuple[str, ...]
) -> None:
    assert main(["-c", str(cfg.path), *change]) == 0
    assert (gym / OWN).read_bytes() == b"mine" and (gym / "notes.txt").is_file()
    assert "Beta - Two.mp3" not in _names(gym) or change[0] != "remove"


@pytest.mark.parametrize("change", [("sort", "Gym", "artist"), ("delete", "Gym")], ids=" ".join)
def test_the_last_copy_of_a_song_stays(cfg: MusicConfig, gym: Path, change: tuple[str, ...]) -> None:
    """Its file in Tracks/ was deleted by hand."""
    (cfg.tracks_dir / "Gamma - Three.mp3").unlink()
    assert main(["-c", str(cfg.path), "playlist", *change]) == 0
    assert (gym / "Gamma - Three.mp3").read_bytes() == b"ID3fake-Gamma - Three"


def test_what_stays_of_a_deleted_playlist_is_told(
    cfg: MusicConfig, gym: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["-c", str(cfg.path), "playlist", "delete", "Gym"]) == 0
    assert _names(gym) == [OWN, "notes.txt"]
    told = capsys.readouterr().err
    assert str(gym) in told and f"{OWN}, notes.txt" in told
    assert main(["-c", str(cfg.path), "undo", "Gym"]) == 0
    assert len(_names(gym)) == 6


def test_the_folder_of_a_playlist_goes_with_it(store: PlaylistStore, cfg: MusicConfig) -> None:
    add_track(store, "Gym", _track(cfg, "Alpha - One"), pin=False, position="end")
    store.delete("Gym")
    assert not store.folder("Gym").exists()


def _older_copy(link: Path) -> None:
    """As a tag edit leaves it whose links could not be made again."""
    link.unlink()
    link.write_bytes(b"with the tags from before")


def _dead_link(link: Path) -> None:
    link.unlink()
    try:
        link.symlink_to("../../Tracks/Gone.mp3")
    except OSError:
        pytest.skip("this account may not make links")


def _numbered(link: Path) -> None:
    link.rename(link.with_name(f"002 - {link.name}"))
    _older_copy(link.with_name(f"002 - {link.name}"))


@pytest.mark.parametrize("make", [_older_copy, _dead_link, _numbered])
def test_links_of_older_versions_are_still_removed(
    cfg: MusicConfig, store: PlaylistStore, make: Callable[[Path], None]
) -> None:
    for stem in ("Alpha - One", "Beta - Two"):
        add_track(store, "Gym", _track(cfg, stem), pin=False, position="end")
    make(store.folder("Gym") / "Beta - Two.mp3")
    store.save("Gym", store.load("Gym")[:1])
    assert _names(store.folder("Gym")) == ["Alpha - One.mp3"]


def test_an_older_copy_of_a_song_is_made_a_link_again(cfg: MusicConfig, store: PlaylistStore) -> None:
    add_track(store, "Gym", _track(cfg, "Alpha - One"), pin=False, position="end")
    link = store.folder("Gym") / "Alpha - One.mp3"
    _older_copy(link)
    store.save("Gym", store.load("Gym"))
    assert link.samefile(cfg.tracks_dir / "Alpha - One.mp3")
