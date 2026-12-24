"""`musicctl smart save|delete|starters`, and previews of unsaved rules."""

from __future__ import annotations

import json
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.toml import set_key
from musicctl.history import HISTORY, Play
from musicctl.server import Service
from musicctl.smart.rules import parse_rule, put_rule
from tests.test_smart import FakeHistory, library  # noqa: F401

TEXT = """# mine
[smart."On Repeat"]   # the best
played_min = 3        # at least
sort = "plays"
genre = [
    "rap",  # yes
]

# about the next one
[smart.Other]
limit = 5
"""


def rules(text: str) -> Any:
    return tomllib.loads(text).get("smart", {})


def test_saving_changes_only_what_differs() -> None:
    table = {"played_min": 4, "genre": ["rap"], "limit": 9, "sort": "none"}
    changed = put_rule(TEXT, parse_rule("On Repeat", table))
    assert changed == TEXT.replace("min = 3 ", "min = 4 ").replace('sort = "plays"\n', "").replace(
        "]\n\n# about", "]\nlimit = 9\n\n# about"
    )
    assert put_rule(TEXT, parse_rule("New", {"limit": 1})) == TEXT + "\n[smart.New]\nlimit = 1\n"
    assert rules(put_rule("", parse_rule("All", {}))) == {"All": {}}
    for layout in ('[smart]\n"X" = {limit = 5, sort = "year"}\n', 'smart."X".limit = 5\n', "[smart.X]\n"):
        for new in ({"limit": 6}, {"title": "a"}):
            assert rules(put_rule(layout, parse_rule("X", new))) == {"X": new}


def test_a_rule_is_removed_with_its_settings_and_comments_of_others_stay() -> None:
    assert set_key(TEXT, ("smart", "On Repeat"), None) == "# mine\n" + TEXT[TEXT.index("\n# about") :]
    assert set_key(TEXT, ("smart", "Other"), None) == TEXT[: TEXT.index("[smart.Other]")]
    nested = '[smart.X]\ngenre = [\n["a"],\n]\n[smart.X.deep]\na = 1\n[y]\nb = 1\n'
    assert set_key(nested, ("smart", "X"), None) == "[y]\nb = 1\n"
    for layout in ("[smart]\nX = {limit = 5}\n", "smart.X.limit = 5\n", "[smart.X]\nlimit = 5\n"):
        assert rules(set_key(layout, ("smart", "X"), None)) == {}
    with pytest.raises(ValueError, match="has to be edited"):
        set_key("smart = {X = {limit = 5}, Y = {}}\n", ("smart", "X"), None)


def test_names_and_values_cannot_break_out_of_their_place(sandbox: Path) -> None:
    config = sandbox / "config.toml"
    before = tomllib.loads(config.read_text())
    service = Service(config)
    evil = 'x"]\n[paths]\ntracks_dir = "/etc"\n#\x00\x7f\\'
    answer = service.command(["smart", "save", evil, "--rule", json.dumps({"artist": [evil]})])
    assert answer["ok"], answer
    after = tomllib.loads(config.read_text())
    [(name, rule)] = after.pop("smart").items()
    assert after == before and rule == {"artist": [evil]}
    assert name == answer["data"]["name"] and not set(name) & set('"\n/\x00')
    for bad in ("", "..", "x" * 201, "\ud800"):
        assert not service.command(["smart", "save", bad, "--rule", "{}"])["ok"]
    assert not service.command(["smart", "save", "x", "--rule", '{"title": "\\ud800"}'])["ok"]
    assert tomllib.loads(config.read_text())["smart"].keys() == {name}
    assert not list(sandbox.glob(".*tmp"))


@pytest.mark.parametrize(
    "rule",
    [
        "", "[]", "1", "{", '{"nope": 1}', '{"name": "x"}', '{"limit": "5"}', '{"limit": true}',
        '{"limit": 1.0}', '{"sort": "x"}', '{"title": "("}', '{"where": "nope:1"}', '{"genre": [1]}',
        '{"history": "nope"}', '{"added_within_days": 1000000000000}', '{"limit": null}', "[" * 100000,
    ],
)  # fmt: skip
def test_bad_rules_are_refused_before_anything_is_written(sandbox: Path, rule: str) -> None:
    config = sandbox / "config.toml"
    before = config.read_text()
    service = Service(config)
    for args in (["save", "X"], ["preview"]):
        error = service.command(["smart", *args, "--rule", rule])["error"]
        assert error["exit_code"] == 2 and error["type"] != "RecursionError"
    assert config.read_text() == before


def test_save_list_preview_refresh_delete(library: MusicConfig, sandbox: Path) -> None:  # noqa: F811
    config = sandbox / "config.toml"
    config.write_text("# keep me\n" + config.read_text())
    service = Service(config)

    def smart(*args: str) -> Any:
        answer = service.command(["smart", *args])
        assert answer["ok"], answer
        return answer["data"]

    rule = json.dumps({"genre": "rock", "sort": "year"})
    assert smart("preview", "--rule", rule) == {"": ["Alpha - One", "Gamma - Three"]}
    assert service.command(["-n", "smart", "save", "Rock", "--rule", rule])["ok"] and smart("list") == []
    saved = smart("save", "Rock", "--rule", rule)
    assert (saved["name"], saved["built"], saved["tracks"], saved["played_max"]) == ("Rock", False, None, -1)
    assert saved["genre"] == ("rock",) and smart("list") == [saved]
    smart("refresh", "Rock")
    assert smart("save", "rOCK", "--rule", '{"limit": 1}') == {
        **saved, "genre": (), "sort": "none", "limit": 1, "built": True, "tracks": 2,
    }  # fmt: skip
    assert smart("delete", "rock") == {"deleted": "Rock", "playlist": None}
    assert (sandbox / "Playlists/Rock.m3u8").is_file() and smart("list") == []
    assert service.command(["smart", "save", "Rock", "--rule", rule])["error"]["type"] == "NameTakenError"
    assert smart("list") == [] and smart("save", "Rock", "--overwrite", "--rule", rule)["built"]
    assert service.command(["-n", "smart", "delete", "Rock", "--playlist"])["ok"] and smart("list")
    answer = service.command(["smart", "delete", "Rock", "--playlist"])
    assert answer["data"] == {"deleted": "Rock", "playlist": "Rock"} and answer["meta"]["warnings"] == []
    assert not (sandbox / "Playlists/Rock.m3u8").exists()
    assert service.command(["undo", "Rock"])["data"]["tracks"] == 2
    assert service.command(["smart", "delete", "Rock"])["error"]["exit_code"] == 2
    assert config.read_text().startswith("# keep me\n")


def test_a_new_rule_does_not_take_a_playlist_whose_cleaned_name_it_has(
    library: MusicConfig,  # noqa: F811
    sandbox: Path,
) -> None:
    playlist = sandbox / "Playlists/Road_trip.m3u8"
    playlist.parent.mkdir(exist_ok=True)
    playlist.write_text("#EXTM3U\n")
    before = playlist.read_text(), (sandbox / "config.toml").read_text()
    save = ["smart", "save", "Road/trip", "--rule", "{}"]
    service = Service(sandbox / "config.toml")
    error = service.command(save)["error"]
    assert error["type"] == "NameTakenError" and "'Road_trip'" in error["message"].splitlines()[0]
    assert before == (playlist.read_text(), (sandbox / "config.toml").read_text())
    assert service.command([*save, "--overwrite"])["data"]["name"] == "Road_trip"
    assert service.command(save)["ok"], "the rule is changed, not new"


def test_a_broken_rule_can_be_deleted_or_replaced(sandbox: Path) -> None:
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + '\n[smart.Bad]\nsort = "x"\n')
    service = Service(config)
    assert service.command(["smart", "save", "Bad", "--rule", "{}"])["ok"]
    config.write_text(config.read_text() + 'sort = "x"\n')
    assert service.command(["smart", "delete", "Bad"])["ok"]


def test_starters_are_valid_rules(
    library: MusicConfig,  # noqa: F811
    sandbox: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + '\n[history]\nsource = "fakehist"\n')
    now = datetime.now(UTC)
    plays = [Play.from_label("Alpha - One", now - timedelta(days=200 + d)) for d in range(3)]
    plays += [Play.from_label("Beta - Two", now - timedelta(days=1))]
    monkeypatch.setitem(HISTORY._items, "fakehist", FakeHistory(plays))
    service = Service(sandbox / "config.toml")
    starters = service.command(["smart", "starters"])["data"]
    assert [s["name"] for s in starters] == ["Most Played", "Recently Added", "Forgotten", "Never Played"]
    found = {
        s["name"]: service.command(["smart", "preview", "--rule", json.dumps(s["rule"])])["data"][""]
        for s in starters
    }
    assert (found["Most Played"], found["Forgotten"]) == (["Beta - Two"], ["Alpha - One"])
    assert set(found["Never Played"]) == {"Gamma - Three", "Delta - Four"}
    assert set(found["Recently Added"]) <= {"Alpha - One", "Beta - Two", *found["Never Played"]}
    assert main(["-c", str(sandbox / "config.toml"), "smart", "starters"]) == 0
    assert "smart save 'Forgotten' --rule '{" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    ["save X", "save --rule {}", "save A B --rule {}", "delete", "delete A B", "starters X", "list --rule {}",
     "preview X --rule {}", "refresh --playlist", "refresh --overwrite"],
)  # fmt: skip
def test_usage_mistakes(sandbox: Path, args: str) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "smart", *args.split()]) == 2
