"""Tests for playlist file handling and transformations."""

from __future__ import annotations

import os

import pytest

from musicctl.config import MusicConfig
from musicctl.downloader import TrackResult
from musicctl.playlist_ops import (
    M3UEntry,
    add_track_to_playlist,
    parse_m3u8,
    resolve_insert_index,
    resolve_playlist_name,
    slice_playlist,
    write_m3u,
)


def _track(cfg: MusicConfig, stem: str, duration: int = 100) -> TrackResult:
    return TrackResult(path=cfg.tracks_dir / f"{stem}.mp3", label=stem, duration=duration)


def test_m3u_roundtrip_is_atomic_and_lossless(cfg: MusicConfig) -> None:
    path = cfg.playlists_dir / "Mix.m3u8"
    entries = [M3UEntry(120, "Alpha - One", "../Tracks/Alpha - One.mp3")]
    write_m3u(path, entries)
    assert parse_m3u8(path) == entries
    assert not list(cfg.playlists_dir.glob(".*.tmp"))


@pytest.mark.parametrize(
    ("position", "length", "expected"),
    [("start", 5, 0), ("end", 5, 5), ("3", 5, 2), ("-1", 5, 5), ("-2", 5, 4), (99, 5, 5), (1, 5, 0)],
)
def test_resolve_insert_index(position: str | int, length: int, expected: int) -> None:
    assert resolve_insert_index(position, length) == expected


def test_resolve_insert_index_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        resolve_insert_index("middle", 3)


def test_add_creates_hardlink_m3u8_mpd_and_pin(cfg: MusicConfig) -> None:
    status, pos = add_track_to_playlist(cfg, "Liked", _track(cfg, "Alpha - One"))
    assert (status, pos) == ("added", 1)
    link = cfg.playlists_dir / "Liked" / "Alpha - One.mp3"
    assert link.stat().st_ino == (cfg.tracks_dir / "Alpha - One.mp3").stat().st_ino
    assert [e.filename for e in parse_m3u8(cfg.playlists_dir / "Liked.m3u8")] == ["Alpha - One.mp3"]
    assert cfg.mpd_playlists_dir is not None
    assert (cfg.mpd_playlists_dir / "Liked.m3u").read_text().splitlines()[-1] == "Alpha - One.mp3"
    assert (cfg.state_dir / "local_additions.json").is_file()


def test_add_duplicate_skip_and_move(cfg: MusicConfig) -> None:
    for stem in ("Alpha - One", "Beta - Two"):
        add_track_to_playlist(cfg, "Liked", _track(cfg, stem), pin=False)
    assert add_track_to_playlist(cfg, "Liked", _track(cfg, "Alpha - One"), pin=False)[0] == "skipped"
    status, pos = add_track_to_playlist(
        cfg, "Liked", _track(cfg, "Alpha - One"), position="end", on_duplicate="move", pin=False
    )
    assert (status, pos) == ("moved", 2)
    assert [e.filename for e in parse_m3u8(cfg.playlists_dir / "Liked.m3u8")] == [
        "Beta - Two.mp3",
        "Alpha - One.mp3",
    ]


def test_playlist_names_resolve_case_insensitively(cfg: MusicConfig) -> None:
    add_track_to_playlist(cfg, "Liked", _track(cfg, "Alpha - One"), pin=False)
    assert resolve_playlist_name(cfg.playlists_dir, "liked") == "Liked"
    assert resolve_playlist_name(cfg.playlists_dir, "New/Name") == "New_Name"


def test_slice_exclude_matches_case_insensitively(cfg: MusicConfig) -> None:
    for stem in ("Alpha - One", "Beta - Two", "Gamma - Three"):
        add_track_to_playlist(cfg, "Liked", _track(cfg, stem), pin=False)
    add_track_to_playlist(cfg, "Old", _track(cfg, "Beta - Two"), pin=False)
    slice_playlist(cfg, "liked", "Fresh", exclude_playlists=["old"], pin=False)
    assert [e.filename for e in parse_m3u8(cfg.playlists_dir / "Fresh.m3u8")] == [
        "Alpha - One.mp3",
        "Gamma - Three.mp3",
    ]


def test_slice_into_existing_playlist_keeps_its_casing(cfg: MusicConfig) -> None:
    add_track_to_playlist(cfg, "Chill", _track(cfg, "Alpha - One"), pin=False)
    add_track_to_playlist(cfg, "Liked", _track(cfg, "Beta - Two"), pin=False)
    slice_playlist(cfg, "Liked", "chill", pin=False)
    assert sorted(p.name for p in cfg.playlists_dir.glob("*.m3u8")) == ["Chill.m3u8", "Liked.m3u8"]
    assert os.listdir(cfg.playlists_dir / "Chill") == ["Beta - Two.mp3"]
