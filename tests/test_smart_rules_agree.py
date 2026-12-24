"""Smart rules say the same as the filter language, whatever else a rule has: tags, accents, histories, order."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.history import HISTORY, Play
from musicctl.smart.context import EvalContext
from musicctl.smart.engine import evaluate
from musicctl.smart.refresh import in_order, refresh_rules
from musicctl.smart.rules import SmartRule, parse_rule
from musicctl.smart.tags import Tags
from tests.test_smart import FakeHistory

NOON = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def song(cfg: MusicConfig, stem: str, **tags: str) -> Path:
    path = cfg.tracks_dir / f"{stem}.mp3"
    path.write_bytes(b"")
    ID3().save(path)
    audio = EasyID3(path)
    audio.update(tags)
    audio.save()
    return path


def found(cfg: MusicConfig, **table: object) -> list[str]:
    ctx = EvalContext(cfg, open_app(cfg).store)
    return [c.filename.removesuffix(".mp3") for c in evaluate(parse_rule("T", table), ctx)]


def built(cfg: MusicConfig, *rules: SmartRule, dry_run: bool = False) -> dict[str, int]:
    return {r.name: r.tracks for r in refresh_rules(cfg, open_app(cfg).store, list(rules), dry_run)}


@pytest.mark.parametrize("more", [{}, {"sort": "title"}, {"sort": "added"}])
@pytest.mark.parametrize("rule", [{"artist": ["Juno Reed"]}, {"artist": ["AC/DC"]}, {"title": "^harbour$"}])
def test_the_tags_count_whatever_the_order_is(
    cfg: MusicConfig, rule: dict[str, object], more: dict[str, object]
) -> None:
    song(cfg, "Track01", artist="AC/DC" if rule.get("artist") == ["AC/DC"] else "Juno Reed", title="Harbour")
    assert found(cfg, **rule, **more) == ["Track01"]


@pytest.mark.parametrize("more", [{}, {"sort": "title"}])
def test_a_rule_for_the_file_name_goes_on_working(cfg: MusicConfig, more: dict[str, object]) -> None:
    song(cfg, "Juno Reed - Harbour", artist="JunoReedVEVO", title="Harbour (Official Video)")
    assert found(cfg, title="^harbour$", **more) == ["Juno Reed - Harbour"]
    assert found(cfg, artist="juno reed", **more) == ["Juno Reed - Harbour"]


@pytest.mark.parametrize(
    ("rule", "where"),
    [({"artist": ["beyonce"]}, "artist:beyonce"), ({"genre": ["variete"]}, "genre:variete"),
     ({"artist": ["احمد"]}, "artist:احمد")],
)  # fmt: skip
def test_accents_count_as_little_as_in_a_filter(
    cfg: MusicConfig, rule: dict[str, object], where: str
) -> None:
    song(cfg, "Halo", artist="Beyoncé", title="Halo", genre="Variété")
    song(cfg, "Song", artist="أحمد", title="Song")
    assert found(cfg, **rule) == found(cfg, where=where)
    assert len(found(cfg, **rule)) == 1


def test_where_counts_the_plays_of_the_history_of_the_rule(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = FakeHistory([Play.from_label("Beta - Two", NOON)] * 3)
    monkeypatch.setitem(HISTORY._items, "all", here)
    monkeypatch.setitem(HISTORY._items, "other", FakeHistory([Play.from_label("Alpha - One", NOON)]))
    ctx = EvalContext(cfg, open_app(cfg).store)

    def names(**table: object) -> list[str]:
        return [c.label for c in evaluate(parse_rule("T", table), ctx)]

    assert names(history="other", where="plays>0") == names(history="other", played_min=1) == ["Alpha - One"]
    assert names(where="plays>0") == ["Beta - Two"]


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("use", ["in_playlist", "source"])
def test_one_refresh_is_enough_for_a_rule_that_uses_a_later_one(
    cfg: MusicConfig, use: str, dry_run: bool
) -> None:
    second = parse_rule("Second", {"artist": "alpha"})
    first = parse_rule("First", {use: ["Second" if dry_run else "second"]})
    expected = 0 if dry_run and use == "source" else 1
    assert list(built(cfg, first, second, dry_run=dry_run).items()) == [("First", expected), ("Second", 1)]


def test_a_filter_sees_the_playlists_that_were_just_filled(cfg: MusicConfig) -> None:
    rules = [
        parse_rule("Before", {"where": "playlist:chosen"}),
        parse_rule("Chosen", {"artist": "alpha"}),
        parse_rule("After", {"where": "playlist:chosen"}),
    ]
    assert built(cfg, *rules) == {"Before": 0, "Chosen": 1, "After": 1}


def test_rules_in_a_circle_and_those_that_use_no_other_keep_their_order() -> None:
    rules = [
        parse_rule("Top", {"source": ["Left"]}),
        parse_rule("Right", {"not_in_playlist": ["left"]}),
        parse_rule("Left", {"not_in_playlist": ["RIGHT"]}),
        parse_rule("Alone", {}),
        parse_rule("Self", {"not_in_playlist": ["Self"]}),
    ]
    assert [r.name for r in in_order(rules)] == ["Alone", "Self", "Right", "Left", "Top"]


def test_the_songs_have_their_length(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "musicctl.smart.tags.read_tags", lambda _path: Tags(duration=40, mtime=NOON.timestamp())
    )
    built(cfg, parse_rule("Recent", {"sort": "added"}))
    text = open_app(cfg).store.index_path("Recent").read_text(encoding="utf-8")
    assert set(re.findall(r"#EXTINF:(\d+)", text)) == {"40"}


def test_the_disk_is_not_asked_for_each_song(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = EvalContext(cfg, open_app(cfg).store)
    _ = ctx.tags
    asked: list[Path] = []
    is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: asked.append(path) or is_file(path))
    for table in ({"never_played": True}, {"added_within_days": 30, "sort": "added"}):
        assert evaluate(parse_rule("T", table), ctx)
    assert [path for path in asked if path.parent == cfg.tracks_dir] == []


def test_the_stage_history_keeps_the_file_of_a_play(
    cfg: MusicConfig, sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = song(cfg, "Track01", artist="Juno Reed", title="Harbour")
    play = Play(NOON, "Juno Reed", "Harbour", os.fspath(path))
    monkeypatch.setitem(HISTORY._items, "all", FakeHistory([play]))
    config = ["-c", str(sandbox / "config.toml"), "--json"]
    assert main([*config, "query", "history"]) == 0
    [track] = json.loads(capsys.readouterr().out)["data"]["tracks"]
    assert (track["label"], track["file"]) == ("Juno Reed - Harbour", "Track01.mp3")


@pytest.mark.parametrize("use", ["source", "in_playlist", "not_in_playlist"])
def test_a_rule_that_names_a_playlist_that_is_gone_keeps_its_songs(
    cfg: MusicConfig, use: str, caplog: pytest.LogCaptureFixture
) -> None:
    chill = parse_rule("Chill", {"artist": "alpha"})
    assert built(cfg, chill) == {"Chill": 1}
    renamed = parse_rule("Chill", {use: ["Gym"]})
    assert built(cfg, renamed, parse_rule("Other", {"artist": "beta"})) == {"Other": 1}
    assert "'Chill' stays as it is. Playlist not found: Gym" in caplog.text
    store = open_app(cfg).store
    assert [entry.filename for entry in store.load("Chill")] == ["Alpha - One.mp3"]


def test_liked_songs_and_a_rule_that_was_not_built_yet_are_not_gone(cfg: MusicConfig, sandbox: Path) -> None:
    path = sandbox / "config.toml"
    path.write_text(
        path.read_text(encoding="utf-8") + '\n[smart.Later]\nartist = "alpha"\n', encoding="utf-8"
    )
    everything = len(found(cfg))
    assert len(found(load_config(path), not_in_playlist=["liked", "later"])) == everything


def test_a_preview_says_which_playlist_is_gone(
    cfg: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = sandbox / "config.toml"
    rules = '\n[smart.Chill]\nnot_in_playlist = ["Gym"]\n[smart.Alpha]\nartist = "alpha"\n'
    path.write_text(path.read_text(encoding="utf-8") + rules, encoding="utf-8")
    config = ["-c", str(path), "--json", "smart", "preview"]
    assert main([*config, "Chill"]) == 2
    assert "Gym" in json.loads(capsys.readouterr().out)["error"]["message"]
    assert main(config) == 0
    assert list(json.loads(capsys.readouterr().out)["data"]) == ["Alpha"]


def test_a_rebuild_of_one_rule_fails_when_its_playlist_is_gone(
    cfg: MusicConfig, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = sandbox / "config.toml"
    path.write_text(
        path.read_text(encoding="utf-8") + '\n[smart.Chill]\nsource = ["Gym"]\n', encoding="utf-8"
    )
    assert main(["-c", str(path), "--json", "smart", "refresh", "--no-refresh", "Chill"]) == 2
    answer = json.loads(capsys.readouterr().out)
    assert "Chill" in answer["error"]["message"] and "Gym" in answer["meta"]["warnings"][0]
