"""Duplicate audio files: detection, merging without losing anything, and the sync afterwards."""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import wave
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tarab.app import open_app
from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.manifest import load_manifest, pin_track
from tarab.core.merged import merged_files, record_merged
from tarab.core.models import PlaylistEntry
from tarab.download.local import find_existing_in_tracks
from tarab.history.base import Play
from tarab.history.stats import count_plays, played_files
from tarab.ops.audio_duplicates import DuplicateGroup, Fingerprints, find_duplicates, merge_duplicates
from tarab.smart.tags import TagCache, Tags
from tarab.sync.index import load_index, save_index
from tests.test_sync_engine import FakeSource, remote
from tests.test_sync_engine import files as entries_of
from tests.test_sync_engine import run as run_sync

FPCALC = shutil.which("fpcalc")
"""Looked up before the fixture hides the PATH."""


def song(path: Path, seconds: float = 8, rate: int = 8000, notes: int = 1) -> Path:
    """A WAV melody; `notes` picks the tune, `rate` the quality."""
    samples = (
        int(9000 * math.sin(2 * math.pi * 220 * (1 + (int(i / rate * 2) * notes * 7 % 12) / 12) * i / rate))
        for i in range(int(seconds * rate))
    )
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return path


@pytest.fixture
def lib(cfg: MusicConfig) -> MusicConfig:
    """`Alpha - Song` twice (the official-audio copy is better), and unrelated files."""
    for old in cfg.tracks_dir.iterdir():
        old.unlink()
    song(cfg.tracks_dir / "Alpha - Song.wav", rate=8000)
    song(cfg.tracks_dir / "Alpha, Beta - Song (Official Audio).wav", rate=16000)
    song(cfg.tracks_dir / "Alpha - Song (Live).wav")
    song(cfg.tracks_dir / "Gamma - Other.wav")
    return cfg


KEPT = "Alpha, Beta - Song (Official Audio).wav"
OLD = "Alpha - Song.wav"


def groups(cfg: MusicConfig) -> list[tuple[str, list[str]]]:
    found = find_duplicates(cfg.tracks_dir, TagCache(cfg.state_dir).scan(cfg.tracks_dir))
    return [(g.keep, g.others) for g in found.groups]


def cli(cfg: MusicConfig, *args: str) -> int:
    return main(["-c", str(cfg.path), *args])


def save(cfg: MusicConfig, name: str, *filenames: str) -> None:
    store = open_app(cfg).store
    store.save(name, [PlaylistEntry(8, Path(f).stem, f"../Tracks/{f}") for f in filenames])


def test_finds_copies_but_not_other_versions(lib: MusicConfig) -> None:
    assert groups(lib) == [(KEPT, [OLD])]


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Alpha - Song", "Alpha - Song [HD]", True),
        ("Alpha - Song", "AlphaVEVO - Song (Official Video)", True),
        ("Alpha - Song", "Some Channel - Alpha - Song (Lyrics)", True),
        ("Alpha - Song", "Alpha - Song (1)", True),
        ("Alpha - Song", "Alpha - Song feat. Beta - Gamma Remix", False),
        ("Alpha - Song", "Alpha - Song (Official Live Video)", False),
        ("Alpha - Song", "Alpha - Song - Acoustic", False),
        ("Alpha - Song", "Alpha - Song - slowed", False),
        ("Alpha - Song", "Omega - Song", False),
        ("فيروز - نسم علينا الهوى", "فيروز - نسم علينا الهوى (Official Audio)", True),
    ],
)
def test_names(cfg: MusicConfig, one: str, other: str, same: bool) -> None:
    for stem in (one, other):
        (cfg.tracks_dir / f"{stem}.mp3").write_bytes(b"x")
    tags = {f"{stem}.mp3": Tags(duration=200) for stem in (one, other)}
    assert bool(find_duplicates(cfg.tracks_dir, tags).groups) == same


def test_length_and_version_tags_separate_files(cfg: MusicConfig) -> None:
    """Audio that cannot be read is never guessed."""
    for name in ("Alpha - Song.mp3", "Alpha - Song (1).mp3"):
        (cfg.tracks_dir / name).write_bytes(b"x")

    def found(**other: Any) -> bool:
        tags = {"Alpha - Song.mp3": Tags(duration=200), "Alpha - Song (1).mp3": Tags(**other)}
        return bool(find_duplicates(cfg.tracks_dir, tags).groups)

    assert found(duration=203)
    assert not found(duration=204)
    assert not found(duration=0)
    assert not found(duration=200, artist="Alpha", title="Song (Live)")


def test_preview_changes_nothing(lib: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    save(lib, "Mix", OLD)
    before = sorted(p.name for p in lib.tracks_dir.iterdir())
    for args in (("duplicates",), ("-n", "duplicates", "--merge"), ("query", "library | duplicates")):
        assert cli(lib, *args) == 0
        assert sorted(p.name for p in lib.tracks_dir.iterdir()) == before
        assert entries_of(lib, "Mix") == [OLD]
        assert not (lib.state_dir / "merged_files.json").exists()
    out = capsys.readouterr().out
    assert f"keep {KEPT}\n     {OLD}" in out and "1 duplicate file in 1 group (merge them" in out


def test_merge_repoints_everything_and_trashes_the_copy(lib: MusicConfig) -> None:
    content = (lib.tracks_dir / OLD).read_bytes()
    (lib.tracks_dir / "Alpha - Song.lrc").write_text("[00:01.00]la")
    save(lib, "Mix", "Gamma - Other.wav", OLD)
    save(lib, "Both", OLD, KEPT)
    pin_track(lib.state_dir, "Mix", OLD, "Alpha - Song", 8, position="start")
    pin_track(lib.state_dir, "Both", OLD, "Alpha - Song", 8, position="end")
    pin_track(lib.state_dir, "Both", KEPT, "Alpha - Song", 8, position="end")
    save_index(lib.state_dir, {"id1": OLD, "id2": "Gamma - Other.wav"})
    (lib.state_dir / "ytmusic_push.json").write_text(json.dumps({"playlists": {}, "videos": {OLD: "vid"}}))
    (lib.state_dir / "lyrics_offsets.json").write_text(json.dumps({str(lib.tracks_dir / OLD): 1.5}))

    assert cli(lib, "duplicates", "--merge", "--no-refresh") == 0

    assert entries_of(lib, "Mix") == ["Gamma - Other.wav", KEPT]
    assert entries_of(lib, "Both") == [KEPT]
    assert sorted(os.listdir(lib.playlists_dir / "Mix")) == [KEPT, "Gamma - Other.wav"]
    assert (lib.playlists_dir / "Mix" / KEPT).samefile(lib.tracks_dir / KEPT)
    pins = {name: [p["file"] for p in entries] for name, entries in load_manifest(lib.state_dir).items()}
    assert pins == {"Mix": [KEPT], "Both": [KEPT]}
    assert load_manifest(lib.state_dir)["Mix"][0]["position"] == "start"
    assert load_index(lib.state_dir) == {"id1": KEPT, "id2": "Gamma - Other.wav"}
    assert json.loads((lib.state_dir / "ytmusic_push.json").read_text())["videos"] == {KEPT: "vid"}
    assert json.loads((lib.state_dir / "lyrics_offsets.json").read_text())[str(lib.tracks_dir / KEPT)] == 1.5
    assert (lib.tracks_dir / KEPT).with_suffix(".lrc").read_text() == "[00:01.00]la"
    assert not (lib.tracks_dir / OLD).exists() and not (lib.tracks_dir / "Alpha - Song.lrc").exists()
    (trash,) = (lib.state_dir / "trash").iterdir()
    assert sorted(os.listdir(trash)) == ["Alpha - Song.lrc", OLD, "contents.json"]
    assert (trash / OLD).read_bytes() == content
    assert groups(lib) == []


def test_shared_lyrics_stay_with_the_remaining_file(cfg: MusicConfig) -> None:
    for name in ("Alpha - Song.flac", "Alpha - Song.mp3", "Alpha - Song.lrc"):
        (cfg.tracks_dir / name).write_text(name)
    merge_duplicates(open_app(cfg).store, [DuplicateGroup("Alpha - Song.flac", ["Alpha - Song.mp3"], False)])
    assert (cfg.tracks_dir / "Alpha - Song.lrc").is_file()


def test_sync_neither_downloads_nor_resurrects_a_merged_file(lib: MusicConfig) -> None:
    """Neither remote name is in the name of the kept file, so only the record of the merge can match them."""
    shutil.move(lib.tracks_dir / OLD, lib.tracks_dir / "Beta - Song (feat. Alpha).wav")
    source = FakeSource([remote("Song (feat. Alpha)", "Beta", "Mix", 1, sid="known")])
    run_sync(lib, source)
    merge_duplicates(
        open_app(lib).store, [DuplicateGroup("Gamma - Other.wav", ["Beta - Song (feat. Alpha).wav"], True)]
    )
    run_sync(lib, source)
    run_sync(lib, FakeSource([remote("Song (feat. Alpha)", "Beta", "New", 1, sid="unknown")]))
    assert source.downloaded == []
    assert entries_of(lib, "Mix") == entries_of(lib, "New") == ["Gamma - Other.wav"]
    assert not (lib.tracks_dir / "Beta - Song (feat. Alpha).wav").exists()
    assert load_index(lib.state_dir) == {"known": "Gamma - Other.wav", "unknown": "Gamma - Other.wav"}


def test_other_lookups_follow_the_merge(lib: MusicConfig) -> None:
    """The snapshot still names the merged file."""
    save(lib, "Mix", "Gamma - Other.wav", OLD)
    assert cli(lib, "rm", "Mix", "2", "--no-refresh") == 0
    merge_duplicates(open_app(lib).store, [DuplicateGroup("Gamma - Other.wav", [OLD], True)])
    merged = merged_files(lib)
    assert find_existing_in_tracks(lib.tracks_dir, "Alpha", "Song", merged) == lib.tracks_dir / KEPT
    (lib.tracks_dir / KEPT).unlink()
    assert (
        find_existing_in_tracks(lib.tracks_dir, "Alpha", "Song", merged)
        == lib.tracks_dir / "Gamma - Other.wav"
    )
    now = datetime.now(UTC)
    plays = [
        Play(artist="Alpha", title="Song", played_at=now),
        Play(artist="x", title="y", played_at=now, path=f"/elsewhere/{OLD}"),
    ]
    assert count_plays(plays, played_files(plays, lib.tracks_dir, merged))["Gamma - Other.wav"].count == 2
    assert cli(lib, "undo", "Mix", "--no-refresh") == 0
    assert entries_of(lib, "Mix") == ["Gamma - Other.wav"]


def test_a_restored_file_is_itself_again(lib: MusicConfig) -> None:
    """Chains lead to the last file."""
    record_merged(lib.state_dir, {"Old.wav": OLD})
    record_merged(lib.state_dir, {OLD: KEPT})
    (lib.tracks_dir / OLD).unlink()
    assert merged_files(lib) == {"Old.wav": KEPT, OLD: KEPT}
    song(lib.tracks_dir / OLD)
    assert merged_files(lib) == {"Old.wav": KEPT}


def test_failed_move_keeps_the_file(lib: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr("tarab.ops.trash.replace", full)
    save(lib, "Mix", OLD)
    assert cli(lib, "duplicates", "--merge", "--no-refresh") == 1
    assert (lib.tracks_dir / OLD).is_file() and entries_of(lib, "Mix") == [KEPT]


def test_pipeline_merges_only_its_tracks(lib: MusicConfig) -> None:
    save(lib, "Mix", OLD, "Gamma - Other.wav")
    assert cli(lib, "list Mix | duplicates --merge") == 0
    assert (lib.tracks_dir / OLD).is_file()
    assert cli(lib, "library | duplicates --merge | add Kept", "--no-refresh") == 0
    assert entries_of(lib, "Kept") == [KEPT] and not (lib.tracks_dir / OLD).exists()


@pytest.mark.skipif(FPCALC is None, reason="fpcalc is not installed")
def test_fingerprints_decide_when_available(lib: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(Path(str(FPCALC)).parent))
    for name in (OLD, KEPT):
        song(lib.tracks_dir / name, seconds=20, rate=16000)
    assert Fingerprints().same(lib.tracks_dir / OLD, lib.tracks_dir / KEPT)
    assert groups(lib) == [(KEPT, [OLD])] or groups(lib) == [(OLD, [KEPT])]
    song(lib.tracks_dir / OLD, seconds=20, rate=16000, notes=5)
    found = find_duplicates(lib.tracks_dir, TagCache(lib.state_dir).scan(lib.tracks_dir))
    assert found.groups == [] and len(found.different_audio) == 1 and found.by_sound
    monkeypatch.setenv("PATH", "")
    assert not find_duplicates(lib.tracks_dir, {}).by_sound


def test_backup_rejects_unsafe_merged_names() -> None:
    from tarab.backup.state import parse_state

    assert parse_state("merged_files.json", '{"A - B.mp3": "A - B.opus"}')
    with pytest.raises(ValueError, match="invalid song name"):
        parse_state("merged_files.json", '{"A - B.mp3": "../../etc/passwd"}')
