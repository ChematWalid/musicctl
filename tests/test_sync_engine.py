"""Sync engine behaviour with an offline fake source."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tarab.app import open_app
from tarab.core.config import MusicConfig
from tarab.core.manifest import pin_track
from tarab.core.models import TrackResult
from tarab.errors import TarabError
from tarab.ops.edit import add_track
from tarab.sources.base import FetchRequest, RemoteTrack
from tarab.sync import grouping
from tarab.sync.engine import SyncEngine, SyncOptions
from tarab.sync.grouping import group_playlists


def remote(title: str, artist: str, playlist: str, pos: int, url: str = "", sid: str = "") -> RemoteTrack:
    return RemoteTrack(
        source_id=sid or f"id-{title}",
        url=f"https://example/{title}",
        title=title,
        artists=(artist,),
        duration=100 + pos,
        playlist=playlist,
        playlist_url=url or f"https://example/pl/{playlist}",
        position=pos,
    )


class FakeSource:
    """Returns canned tracks; "downloads" by creating the expected file."""

    name = "fake"

    def __init__(self, tracks: list[RemoteTrack]) -> None:
        self.tracks = tracks
        self.downloaded: list[str] = []

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def fetch(self, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
        return self.tracks

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: Any = None
    ) -> list[Path]:
        paths = []
        for t in tracks:
            path = cfg.tracks_dir / f"{t.expected_stem}.mp3"
            path.write_bytes(b"downloaded")
            self.downloaded.append(t.expected_stem)
            paths.append(path)
        return paths


def run(cfg: MusicConfig, source: FakeSource, request: FetchRequest | None = None, **opts: bool) -> object:
    app = open_app(cfg)
    engine = SyncEngine(cfg, app.store, app.sinks, source)
    return engine.run(request or FetchRequest(), SyncOptions(**opts))


def files(cfg: MusicConfig, name: str) -> list[str]:
    return [e.filename for e in open_app(cfg).store.load(name)]


def test_sync_writes_playlists_in_remote_order_and_downloads_missing(cfg: MusicConfig) -> None:
    source = FakeSource(
        [remote("Two", "Beta", "Mix", 2), remote("One", "Alpha", "Mix", 1), remote("New", "Zeta", "Mix", 3)]
    )
    report = run(cfg, source)
    assert source.downloaded == ["Zeta - New"]
    assert files(cfg, "Mix") == ["Alpha - One.mp3", "Beta - Two.mp3", "Zeta - New.mp3"]
    index = json.loads((cfg.state_dir / "tracks_index.json").read_text())
    assert index["id-New"] == "Zeta - New.mp3"
    assert report.downloaded == 1 and report.failed_downloads == 0  # type: ignore[attr-defined]
    assert report.new_files == ["Zeta - New.mp3"]  # type: ignore[attr-defined]
    assert cfg.mpd_playlists_dir is not None and (cfg.mpd_playlists_dir / "Mix.m3u").is_file()


def test_pins_are_preserved_at_their_position(cfg: MusicConfig) -> None:
    pin_track(cfg.state_dir, "Mix", "Delta - Four.mp3", "Delta - Four", 7, position="start")
    run(cfg, FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)]))
    assert files(cfg, "Mix") == ["Delta - Four.mp3", "Alpha - One.mp3", "Beta - Two.mp3"]


def test_negative_pin_position_means_from_the_end(cfg: MusicConfig) -> None:
    pin_track(cfg.state_dir, "Mix", "Delta - Four.mp3", "Delta - Four", 7, position="-1")
    run(cfg, FakeSource([remote("One", "Alpha", "Mix", 1), remote("Two", "Beta", "Mix", 2)]))
    assert files(cfg, "Mix")[-1] == "Delta - Four.mp3"


def test_same_name_playlists_are_disambiguated() -> None:
    playlists, unique = group_playlists(
        [remote("One", "Alpha", "Chill", 1, url="u1"), remote("Two", "Beta", "Chill", 1, url="u2")]
    )
    assert sorted(playlists) == ["Chill", "Chill (2)"]
    assert len(unique) == 2


def test_remove_deleted_only_touches_playlists_the_source_created(cfg: MusicConfig) -> None:
    store = open_app(cfg).store
    add_track(
        store,
        "LocalOnly",
        TrackResult(cfg.tracks_dir / "Gamma - Three.mp3", "Gamma - Three", 1),
        pin=False,
        position="end",
    )
    run(cfg, FakeSource([remote("One", "Alpha", "A", 1), remote("Two", "Beta", "B", 1)]))
    report = run(cfg, FakeSource([remote("One", "Alpha", "A", 1)]), remove_deleted_playlists=True)
    assert report.playlists_removed == ["B"]  # type: ignore[attr-defined]
    assert store.names() == ["A", "LocalOnly"]


def test_prune_orphans_keeps_tracks_used_by_local_playlists(cfg: MusicConfig) -> None:
    store = open_app(cfg).store
    add_track(
        store,
        "LocalOnly",
        TrackResult(cfg.tracks_dir / "Gamma - Three.mp3", "Gamma - Three", 1),
        pin=False,
        position="end",
    )
    report = run(cfg, FakeSource([remote("One", "Alpha", "A", 1)]), prune_orphans=True)
    remaining = sorted(p.name for p in cfg.tracks_dir.iterdir())
    assert remaining == ["Alpha - One.mp3", "Gamma - Three.mp3"]
    assert report.orphans_pruned == 2  # type: ignore[attr-defined]


def test_dry_run_writes_nothing(cfg: MusicConfig) -> None:
    source = FakeSource([remote("New", "Zeta", "Mix", 1)])
    run(cfg, source, dry_run=True)
    assert source.downloaded == []
    assert not (cfg.playlists_dir / "Mix.m3u8").exists()
    assert not (cfg.state_dir / "tracks_index.json").exists()


def test_spotify_sync_entrypoint_maps_to_sync_command(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tarab import entrypoints

    seen: list[list[str]] = []
    monkeypatch.setattr(entrypoints, "main", lambda argv: seen.append(argv) or 0)
    assert entrypoints.spotify_sync(["--dry-run", "--config", "x.toml"]) == 0
    assert seen == [["--lock-timeout", "3600", "sync", "spotify", "--dry-run", "--config", "x.toml"]]


class FailingSource(FakeSource):
    """Never manages to download anything."""

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: Any = None
    ) -> list[Path]:
        self.downloaded += [t.expected_stem for t in tracks]
        return []


def test_repeated_failures_are_retried_weekly_and_only_new_ones_count(cfg: MusicConfig) -> None:
    source = FailingSource([remote("Gone", "Nobody", "Mix", 1)])
    first = run(cfg, source)
    assert (first.failed_downloads, first.new_failures) == (1, 1)  # type: ignore[attr-defined]
    for _ in range(2):
        again = run(cfg, source)
        assert (again.failed_downloads, again.new_failures) == (1, 0)  # type: ignore[attr-defined]
    skipped = run(cfg, source)
    assert skipped.skipped_known_failures == 1 and skipped.failed_downloads == 0  # type: ignore[attr-defined]
    assert source.downloaded == ["Nobody - Gone"] * 3


@pytest.mark.parametrize("gone", ["Tracks", "Playlists"])
@pytest.mark.parametrize("dry_run", [True, False])
def test_a_sync_stops_when_a_disk_is_gone(cfg: MusicConfig, sandbox: Path, gone: str, dry_run: bool) -> None:
    """Else it would delete the songs that no playlist has, or download all of them again onto another disk."""
    add_track(
        open_app(cfg).store,
        "Mine",
        TrackResult(cfg.tracks_dir / "Beta - Two.mp3", "Beta - Two", 1),
        position="end",
    )
    (sandbox / gone).rename(sandbox / "away")
    before = sorted(sandbox.rglob("*"))
    source = FakeSource([remote("One", "Alpha", "Mix", 1), remote("New", "Zeta", "Mix", 2)])
    with pytest.raises(TarabError, match="Connect its disk first"):
        run(cfg, source, prune_orphans=True, dry_run=dry_run)
    assert source.downloaded == [] and sorted(sandbox.rglob("*")) == before


def test_the_first_sync_makes_the_folder_of_the_playlists(cfg: MusicConfig) -> None:
    """The user has only said where the songs are."""
    cfg.playlists_dir.rmdir()
    run(cfg, FakeSource([remote("One", "Alpha", "Mix", 1)]))
    assert files(cfg, "Mix") == ["Alpha - One.mp3"]


A, B = remote("One", "Alpha", "Mix", 1, url="a"), remote("Two", "Beta", "Mix", 1, url="b")
ONE, TWO = ["Alpha - One.mp3"], ["Beta - Two.mp3"]


def lists(cfg: MusicConfig) -> dict[str, list[str]]:
    return {name: files(cfg, name) for name in open_app(cfg).store.names()}


@pytest.mark.parametrize("fetched", [[B], [B, A]], ids=["one of them", "another order"])
def test_two_playlists_with_one_name_stay_apart(cfg: MusicConfig, fetched: list[RemoteTrack]) -> None:
    run(cfg, FakeSource([A, B]))
    assert lists(cfg) == {"Mix": ONE, "Mix (2)": TWO}
    partial = FetchRequest(queries=("b",) if len(fetched) == 1 else ())
    run(cfg, FakeSource(fetched), partial)
    assert lists(cfg) == {"Mix": ONE, "Mix (2)": TWO}


def test_a_number_is_not_one_that_a_playlist_is_called_by_itself(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([A, B, remote("Three", "Gamma", "Mix (2)", 1, url="c")]))
    assert lists(cfg) == {"Mix": ONE, "Mix (2)": ["Gamma - Three.mp3"], "Mix (3)": TWO}


def test_a_playlist_that_was_made_anew_on_the_service_keeps_its_name(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([A]))
    run(cfg, FakeSource([B]))
    assert lists(cfg) == {"Mix": TWO}


def test_a_playlist_that_was_renamed_on_the_service_gets_the_new_name(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([A, B]))
    party = remote("Two", "Beta", "Party", 1, url="b")
    run(cfg, FakeSource([A, party]), remove_deleted_playlists=True)
    assert lists(cfg) == {"Mix": ONE, "Party": TWO}


def test_an_empty_playlist_keeps_its_name_from_one_that_is_called_the_same(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([A, B]))
    run(cfg, FakeSource([B]), FetchRequest(empty=["Mix"]))
    assert lists(cfg) == {"Mix": ONE, "Mix (2)": TWO}


def test_a_dry_run_remembers_no_names(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([B, A]), dry_run=True)
    run(cfg, FakeSource([A, B]))
    assert lists(cfg) == {"Mix": ONE, "Mix (2)": TWO}


def test_names_that_are_one_file_are_not_given_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows "Chill" and "chill" are."""
    monkeypatch.setattr(grouping, "same_file", str.casefold)
    playlists, _ = group_playlists(
        [remote("One", "Alpha", "Chill", 1, url="a"), remote("Two", "Beta", "chill", 1, url="b")]
    )
    assert sorted(playlists) == ["Chill", "chill (2)"]


def test_two_addresses_never_share_a_name_even_if_both_had_it() -> None:
    """A restored backup can bring that."""
    playlists, _ = group_playlists([A, B], {"a": "Mix", "b": "Mix"})
    assert sorted(playlists) == ["Mix", "Mix (2)"]
