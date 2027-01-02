"""A file that is there but cannot be read is no empty one: nothing is saved over it. A busy one is waited for."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tarab.app import open_app
from tarab.core import activity
from tarab.core.config import MusicConfig
from tarab.core.favourites import set_favourites
from tarab.core.fsutil import atomic_write_text
from tarab.core.manifest import pin_track
from tarab.core.merged import record_merged
from tarab.errors import TarabError, UnreadableError
from tarab.history import journal, lastfm, scrobble
from tarab.history.base import Play
from tarab.lyrics.cache import MissCache
from tarab.lyrics.offsets import Offsets
from tarab.ops.config_file import rewrite
from tarab.ops.library import plan
from tarab.platform.reading import read_if_there, read_text
from tarab.remotes import push_started
from tarab.services import covers, daily_runs, last_played, player_settings, suggestions
from tarab.services.place import Source
from tarab.services.song_address import VideoAddresses
from tarab.services.ytmusic import PushState
from tarab.sinks.device import ConvertedFiles
from tarab.sinks.remote_match import IdCache
from tarab.smart.tags import TagCache
from tarab.sync.failures import FailureLog
from tarab.sync.index import load_index
from tarab.sync.state import SyncedPlaylists
from tarab.tagging.genres import GenreCache

SAVED = "what the user saved"
SONG = "Alpha - One.mp3"
NOW = datetime(2026, 1, 1, tzinfo=UTC)

STORES: dict[str, Callable[[MusicConfig], object]] = {
    "state/synced_playlists.json": lambda cfg: SyncedPlaylists(cfg.state_dir).set("spotify", ["Mix"]),
    "state/ytmusic_push.json": lambda cfg: PushState(cfg.state_dir).save(),
    "state/video_addresses.json": lambda cfg: VideoAddresses(cfg.state_dir).save(),
    "state/lyrics_offsets.json": lambda cfg: Offsets(cfg.state_dir).set("a", 1.0),
    "state/dismissed.json": lambda cfg: suggestions.dismiss(
        cfg.state_dir, ["https://www.youtube.com/watch?v=abcdefghijk"]
    ),
    f"state/{player_settings.FILENAME}": lambda cfg: player_settings.update(cfg.state_dir, volume=3),
    f"state/{last_played.FILENAME}": lambda cfg: last_played.rename_source(
        cfg.state_dir, Source("library"), Source("query")
    ),
    f"state/{daily_runs.FILENAME}": lambda cfg: daily_runs.read(cfg.state_dir),
    "state/remotes/x/Mix.json": lambda cfg: push_started(cfg.state_dir, "x", "Mix"),
    "state/download_failures.json": lambda cfg: FailureLog(cfg.state_dir).save(),
    "state/miss.json": lambda cfg: MissCache(cfg.state_dir, "miss").save(),
    "state/genre_cache.json": lambda cfg: GenreCache(cfg.state_dir).save(),
    "state/x_ids.json": lambda cfg: IdCache(cfg.state_dir, "x").save(),
    "state/device/converted.json": lambda cfg: ConvertedFiles(cfg.state_dir).save(),
    "state/tags_cache.json": lambda cfg: TagCache(cfg.state_dir).scan(cfg.tracks_dir),
    f"state/{covers.FOLDER}/{covers.INDEX}": lambda cfg: covers.covers(cfg, [SONG]),
    "state/tracks_index.json": lambda cfg: load_index(cfg.state_dir),
    "state/local_additions.json": lambda cfg: pin_track(cfg.state_dir, "Mix", SONG, "A", 1, position="end"),
    "state/favourites.json": lambda cfg: set_favourites(cfg.state_dir, ["Mix"], True),
    "state/merged_files.json": lambda cfg: record_merged(cfg.state_dir, {"a.mp3": "b.mp3"}),
    "state/scrobble_state.json": lambda cfg: scrobble.load_cursors(cfg),
    "state/lastfm_session.json": lambda cfg: lastfm._stored(cfg),
    f"state/{plan.PLAN}": lambda cfg: plan.load(cfg.state_dir),
    "state/plays.jsonl": lambda cfg: journal.add(cfg.state_dir / "plays.jsonl", [Play(NOW, "A", "B")]),
    "config.toml": lambda cfg: rewrite(cfg, cfg.path or Path(), lambda text: text + "a = 1\n"),
    "Playlists/Mix.m3u8": lambda cfg: open_app(cfg).store.write("Mix", []),
}

REFUSED = {
    "state/dismissed.json",
    "state/local_additions.json",
    "state/favourites.json",
    "state/merged_files.json",
    f"state/{daily_runs.FILENAME}",
    "state/scrobble_state.json",
    f"state/{plan.PLAN}",
    "config.toml",
    "Playlists/Mix.m3u8",
}
"""These are not replaced when they are damaged: the user has to look at them."""


@pytest.fixture
def locked(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], None]:
    """Nobody can read a file any more: as without rights, or while a program keeps it for itself."""
    if sys.platform == "win32":
        monkeypatch.setattr("tarab.platform.windows.files.WAIT_SECONDS", 0.1)

    def lock(path: Path) -> None:
        read = Path.read_bytes
        monkeypatch.setattr(Path, "read_bytes", lambda self: refuse() if self == path else read(self))

    def refuse() -> bytes:
        raise PermissionError(13, "Permission denied")

    return lock


def kept(path: Path) -> str:
    with path.open(encoding="utf-8") as file:
        return file.read()


@pytest.mark.parametrize("name", STORES)
def test_an_unreadable_file_is_not_overwritten(
    sandbox: Path, cfg: MusicConfig, locked: Callable[[Path], None], name: str
) -> None:
    """The music goes on without these two, with a warning."""
    path = sandbox / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SAVED, encoding="utf-8")
    locked(path)
    told = None
    try:
        STORES[name](cfg)
    except TarabError as exc:
        told = exc
    assert kept(path) == SAVED
    warns = (player_settings.FILENAME, last_played.FILENAME)
    assert path.name in warns or isinstance(told, UnreadableError)
    assert told is None or f"{path} cannot be read: Permission denied." in str(told)


@pytest.mark.parametrize("damage", [b'{"a": "\xff\xfe\x80"}', b'{"a": '], ids=["no UTF-8", "no JSON"])
@pytest.mark.parametrize("name", STORES)
def test_a_damaged_file_starts_anew_or_is_refused(
    sandbox: Path, cfg: MusicConfig, caplog: pytest.LogCaptureFixture, name: str, damage: bytes
) -> None:
    """In a playlist file, any text is a song."""
    path = sandbox / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(damage)
    if name in REFUSED and not (name.endswith(".m3u8") and damage.isascii()):
        with pytest.raises((TarabError, ValueError)):
            STORES[name](cfg)
        assert path.read_bytes() == damage
        return
    with caplog.at_level("INFO", "tarab"):
        STORES[name](cfg)
    assert str(path) in caplog.text or name.endswith(".m3u8")


def test_the_activity_log_is_not_emptied(
    cfg: MusicConfig, locked: Callable[[Path], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With this limit it would be shortened."""
    log = activity.ActivityLog(cfg.state_dir)
    log.start("terminal", "a", "First")
    before = kept(log.path)
    monkeypatch.setattr(activity, "MAX_BYTES", 0)
    locked(log.path)
    with pytest.raises(UnreadableError):
        log.start("terminal", "b", "Second")
    assert kept(log.path).startswith(before)


def test_a_missing_and_a_damaged_file_may_start_anew(cfg: MusicConfig) -> None:
    Offsets(cfg.state_dir).set("a", 1.0)
    Offsets(cfg.state_dir).path.write_text("{", encoding="utf-8")
    Offsets(cfg.state_dir).set("b", 2.0)
    assert Offsets(cfg.state_dir).values == {"b": 2.0}


def test_who_reads_a_file_that_is_replaced_all_the_time_gets_all_of_it(tmp_path: Path) -> None:
    path, ended = tmp_path / "a.json", threading.Event()
    atomic_write_text(path, json.dumps([0] * 5000))
    failed: list[BaseException] = []

    def write() -> None:
        number = 0
        try:
            while not ended.is_set():
                number += 1
                atomic_write_text(path, json.dumps([number] * 5000))
        except BaseException as exc:  # noqa: BLE001
            failed.append(exc)

    writer = threading.Thread(target=write)
    writer.start()
    try:
        deadline, reads = time.monotonic() + 1.5, 0
        while time.monotonic() < deadline:
            found = json.loads(read_text(path))
            assert len(found) == 5000 and len(set(found)) == 1
            assert read_if_there(path) is not None
            reads += 1
    finally:
        ended.set()
        writer.join()
    assert not failed and reads > 10


def test_the_ends_of_lines_are_those_of_every_system(tmp_path: Path) -> None:
    """A folder is no file."""
    (tmp_path / "a").write_bytes(b"a\r\nb\rc\n")
    assert read_text(tmp_path / "a") == "a\nb\nc\n"
    assert read_if_there(tmp_path / "none") is None
    assert read_if_there(tmp_path) is None
