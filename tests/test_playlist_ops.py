"""Tests for the playlist store, codecs, positions and operations."""

from __future__ import annotations

import os

import pytest

from musicctl.app import open_app
from musicctl.core.config import MusicConfig
from musicctl.core.models import PlaylistEntry, TrackResult
from musicctl.core.positions import resolve_insert_index
from musicctl.core.store import PlaylistStore
from musicctl.formats.m3u import M3U
from musicctl.ops.edit import add_track
from musicctl.ops.transform import SliceSpec, slice_into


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
    assert add_track(store, "Liked", _track(cfg, "Alpha - One")) == ("added", 1)
    link = store.folder("Liked") / "Alpha - One.mp3"
    assert link.stat().st_ino == (cfg.tracks_dir / "Alpha - One.mp3").stat().st_ino
    assert _files(store, "Liked") == ["Alpha - One.mp3"]
    assert cfg.mpd_playlists_dir is not None
    assert (cfg.mpd_playlists_dir / "Liked.m3u").read_text().splitlines()[-1] == "Alpha - One.mp3"
    assert (cfg.state_dir / "local_additions.json").is_file()


def test_add_duplicate_skip_and_move(cfg: MusicConfig, store: PlaylistStore) -> None:
    for stem in ("Alpha - One", "Beta - Two"):
        add_track(store, "Liked", _track(cfg, stem), pin=False)
    assert add_track(store, "Liked", _track(cfg, "Alpha - One"), pin=False)[0] == "skipped"
    assert add_track(store, "Liked", _track(cfg, "Alpha - One"), on_duplicate="move", pin=False) == (
        "moved",
        2,
    )
    assert _files(store, "Liked") == ["Beta - Two.mp3", "Alpha - One.mp3"]


def test_playlist_names_resolve_case_insensitively(cfg: MusicConfig, store: PlaylistStore) -> None:
    add_track(store, "Liked", _track(cfg, "Alpha - One"), pin=False)
    assert store.resolve("liked") == "Liked"
    assert store.resolve("New/Name") == "New_Name"


def test_slice_exclude_matches_case_insensitively(cfg: MusicConfig, store: PlaylistStore) -> None:
    for stem in ("Alpha - One", "Beta - Two", "Gamma - Three"):
        add_track(store, "Liked", _track(cfg, stem), pin=False)
    add_track(store, "Old", _track(cfg, "Beta - Two"), pin=False)
    slice_into(open_app(cfg), "liked", "Fresh", SliceSpec(exclude=("old",)), pin=False)
    assert _files(store, "Fresh") == ["Alpha - One.mp3", "Gamma - Three.mp3"]


def test_slice_into_existing_playlist_keeps_its_casing(cfg: MusicConfig, store: PlaylistStore) -> None:
    add_track(store, "Chill", _track(cfg, "Alpha - One"), pin=False)
    add_track(store, "Liked", _track(cfg, "Beta - Two"), pin=False)
    slice_into(open_app(cfg), "Liked", "chill", SliceSpec(), pin=False)
    assert store.names() == ["Chill", "Liked"]
    assert os.listdir(store.folder("Chill")) == ["Beta - Two.mp3"]
