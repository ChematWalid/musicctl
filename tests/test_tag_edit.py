"""`tag edit` changes what the tags of one song say, and `undo --tags` takes that back."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mutagen.id3 import ID3, USLT

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.liked import liked_files
from musicctl.core.models import TrackResult
from musicctl.errors import MusicctlError
from musicctl.history.base import Play
from musicctl.history.stats import plays_by_file
from musicctl.ops.likes import change
from musicctl.smart.tags import has_cover
from musicctl.tagging import edit as editing
from musicctl.tagging.edit import KEEP_PER_SONG, TagEdits, edit, read_values, undo_edit
from musicctl.tagging.write import open_tags, write_cover, write_gain
from tests.test_tag_fill import JPEG, OLD, every_format, needs_ffmpeg, tone

pytestmark = needs_ffmpeg


def run(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *args: str) -> Any:
    code = main(["-c", str(cfg.path), "--json", *args])
    return code, json.loads(capsys.readouterr().out)


def rest(path: Path) -> dict[str, str]:
    """All tags but those that can be edited, and the sound itself."""
    tags = open_tags(path)
    own = {"tit2", "tpe1", "talb", "tdrc", "tcon", "title", "artist", "album", "date", "genre"}
    own |= {"\xa9nam", "\xa9art", "\xa9alb", "\xa9day", "\xa9gen"}
    return {key: str(tags[key]) for key in tags.keys() if key.lower() not in own}  # noqa: SIM118


@every_format
def test_only_what_is_named_changes_and_undo_takes_it_back(cfg: MusicConfig, ext: str) -> None:
    song = tone(cfg.tracks_dir / f"Alpha - Song.{ext}")
    write_cover(song, JPEG)
    write_gain(song, -9.0, 0.9)
    if ext == "mp3":
        tags = ID3(song)
        tags.add(USLT(encoding=3, lang="eng", desc="", text="la la"))
        tags.save(song)
    others, first, length = rest(song), read_values(song), mutagen.File(song).info.length
    changes = {"title": ["Song"], "artist": ["Alpha", "ليل"], "year": ["2016-11-01"], "genre": ["Pop"]}
    assert edit(cfg, song.name, changes) == {name: first[name] for name in changes}
    assert read_values(song) == first | changes
    assert rest(song) == others
    assert has_cover(song)
    assert mutagen.File(song).info.length == length
    assert undo_edit(cfg, song.name)["title"] == ["Alpha - Song (Official Video) [HD]"]
    assert read_values(song) == first
    undo_edit(cfg, song.name)
    assert read_values(song) == first | changes, "undo again does it again"
    assert [path.name for path in cfg.tracks_dir.glob("*Alpha - Song*")] == [song.name]


def test_an_empty_value_removes_the_tag(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    song = tone(cfg.tracks_dir / "Alpha - Song.mp3")
    code, said = run(cfg, capsys, "tag", "edit", song.name, "--album=Red", "--genre=Pop", "--genre=Rock")
    assert (code, said["data"]["before"]) == (0, {"album": [], "genre": []})
    run(cfg, capsys, "tag", "edit", song.name, "--album=")
    assert read_values(song)["album"] == []
    assert read_values(song)["genre"] == ["Pop", "Rock"]
    code, said = run(cfg, capsys, "undo", "--tags", song.name)
    assert (code, said["data"]["tags"]) == (0, {"album": ["Red"]})
    _, said = run(cfg, capsys, "show", song.name)
    assert said["data"]["tags"]["album"] == ["Red"]


def test_what_cannot_be_is_refused_before_anything_changes(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    song = tone(cfg.tracks_dir / "Alpha - Song.mp3")
    before = song.read_bytes()
    for args in (
        ["edit", song.name],
        ["edit", song.name, "--title= "],
        ["edit", song.name, "--year=soon"],
        ["edit", "Nobody.mp3", "--title=X"],
        ["edit", "../Alpha - Song.mp3", "--title=X"],
        ["edit", song.name, "--title=X", "--max=2"],
        ["gain", "--title=X"],
    ):
        assert run(cfg, capsys, "tag", *args)[0] == 2, args
    assert run(cfg, capsys, "undo", "--tags", song.name)[0] == 2
    assert run(cfg, capsys, "-n", "tag", "edit", song.name, "--title=X")[0] == 0
    assert song.read_bytes() == before
    assert not TagEdits(cfg.state_dir).songs


def test_a_failure_leaves_the_file_and_no_other(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    song = tone(cfg.tracks_dir / "Alpha - Song.mp3")
    before, there = song.read_bytes(), sorted(cfg.tracks_dir.iterdir())

    def full(*_: object) -> None:
        raise OSError("No space left on device")

    for name in ("write_fields", "replace"):
        with monkeypatch.context() as broken, pytest.raises(MusicctlError, match="No space left"):
            broken.setattr(editing, name, full)
            edit(cfg, song.name, {"title": ["X"]})
        assert song.read_bytes() == before
        assert sorted(cfg.tracks_dir.iterdir()) == there


def test_undo_does_not_overwrite_what_somebody_else_changed(cfg: MusicConfig) -> None:
    song = tone(cfg.tracks_dir / "Alpha - Song.mp3")
    edit(cfg, song.name, {"title": ["Mine"]})
    editing.write_fields(song, {"title": ["Theirs"]})
    with pytest.raises(MusicctlError, match="changed since"):
        undo_edit(cfg, song.name)
    assert read_values(song)["title"] == ["Theirs"]


def test_the_last_edits_of_a_song_are_kept(cfg: MusicConfig) -> None:
    edits = TagEdits(cfg.state_dir)
    for count in range(KEEP_PER_SONG + 3):
        edits.add("A.mp3", {"title": [str(count)]}, {"title": [str(count + 1)]})
    assert len(edits.songs["A.mp3"]) == KEEP_PER_SONG


def test_playlists_likes_and_plays_keep_the_song(cfg: MusicConfig) -> None:
    app = open_app(cfg)
    song = tone(cfg.tracks_dir / "Alpha - Song.mp3")
    app.store.save("Gym", [app.store.entry_for(TrackResult(song, "Alpha - Song", 4))])
    change(app, [song.name], "like")
    links = [path for path in cfg.playlists_dir.rglob("*.mp3") if path.samefile(song)]
    plays = [
        Play(datetime(2026, 1, 2, tzinfo=UTC), "Alpha", "Song", path=str(song)),
        Play(datetime(2026, 1, 3, tzinfo=UTC), "Alpha", "Song"),
    ]
    edit(cfg, song.name, {"title": ["Other"], "artist": ["Beta"]})
    assert song.stat().st_mtime_ns // 1_000_000_000 == OLD // 1_000_000_000, "when it was added stays"
    assert [e.filename for e in app.store.load("Gym")] == [song.name]
    assert song.name in liked_files(app.store)
    assert plays_by_file(plays, cfg.tracks_dir)[song.name].count == 2
    assert len(links) == 2
    assert all(link.samefile(song) for link in links), "the folders of the playlists have the new file"
    assert not [path for path in cfg.playlists_dir.rglob(".*") if path.is_file()]


def test_a_song_elsewhere_is_changed_where_it_is(cfg: MusicConfig, tmp_path: Path) -> None:
    there = tone(tmp_path / "Alpha - Song.mp3")
    link = cfg.tracks_dir / there.name
    try:
        link.symlink_to(there)
    except OSError:
        shutil.copy2(there, link)
    was_link = link.is_symlink()
    edit(cfg, link.name, {"title": ["X"]})
    assert link.is_symlink() == was_link
    assert read_values(link)["title"] == ["X"]
