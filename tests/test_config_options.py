"""The one table of settings: complete, the same as the code and the example, and what `config set` goes by."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from musicctl.actions import ACTIONS
from musicctl.cli import main
from musicctl.commands import COMMANDS
from musicctl.commands.config_cmd import example_text
from musicctl.core.config import config_from_dict
from musicctl.core.secrets import SECRETS
from musicctl.formats import FORMATS
from musicctl.formats.m3u import M3U
from musicctl.platform.players import NOT_HERE
from musicctl.remotes import REMOTES
from musicctl.services.player import PLAYERS
from musicctl.settings import choices
from musicctl.settings.base import KINDS, Setting
from musicctl.settings.describe import describe, options
from musicctl.settings.groups import GROUPS, PARTS
from musicctl.settings.search import CALLED, begins, narrowed
from musicctl.settings.table import definitions, find, groups, items

ROOT = Path(__file__).parent.parent
ALL = [setting for group in groups().values() for setting in group]
EMPTY = config_from_dict({})
SEARCH = json.loads((ROOT / "tests" / "golden" / "setting_search.json").read_text(encoding="utf-8"))
"""Examples that the search of the GUI is tested with too."""


def now(cfg_text: str = "") -> dict[str, dict[str, Any]]:
    return {it["key"]: it for it in options(config_from_dict(tomllib.loads(cfg_text)))["settings"]}


def example_keys(text: str) -> Iterator[tuple[str, Any, str]]:
    """`(key, value, comment)` of each line that sets something."""
    table = ""
    for line in text.splitlines():
        if found := re.match(r"\[([^\]]+)\]", line):
            table = found[1]
        elif re.match(r"\w+ = ", line):
            [(name, value)] = tomllib.loads(line).items()
            yield f"{table}.{name}", value, line.partition(" # ")[2]


def test_every_key_of_the_example_is_in_the_table() -> None:
    with_optional = re.sub(r"^# (?=\w+ = )", "", example_text(), flags=re.MULTILINE)
    keys = {key for key, _value, _comment in example_keys(with_optional) if not key.startswith("smart.")}
    assert len(keys) > 40 and keys <= {setting.key for setting in ALL}


def test_every_setting_is_in_the_example() -> None:
    """Whether a player is on is told above them."""
    with_optional = re.sub(r"^# (?=\w+ = )", "", example_text(), flags=re.MULTILINE)
    missing = set(definitions()) - {key for key, _value, _comment in example_keys(with_optional)}
    assert missing == {
        f"sinks.{name}.enabled" for name in {"cliamp", "cmus", "mpd", "termusic"}.difference(NOT_HERE)
    }


def test_the_example_tells_the_true_defaults() -> None:
    settings, wrong = now(), []
    for key, value, comment in example_keys(example_text()):
        if key.startswith("smart."):
            continue
        default = settings[key]["default"]
        said = re.search(r"default: ([\w-]+)", comment)
        meant = (
            "none"
            if default in ("", [], None)
            else ", ".join(default)
            if isinstance(default, list)
            else default
        )
        if value != default and (said is None or said[1] != meant):
            wrong.append((key, value, default))
    assert not wrong


def test_each_setting_makes_sense() -> None:
    assert len({setting.key for setting in ALL}) == len(ALL)
    for setting in ALL:
        it = describe(setting, "", EMPTY)
        assert setting.label and it["origin"] == "default" and it["value"] == it["default"], setting.key
        assert it["default"] is None or type(it["default"]) is KINDS[setting.kind][0], setting.key
        assert (setting.kind == "choice") <= bool(it["choices"]), setting.key
        assert not setting.danger or setting.kind == "switch", setting.key
        assert setting.needs is None or find(setting.needs.key), setting.key
        if it["default"] not in (None, "", []):
            assert setting.check(it["default"], EMPTY) == it["default"], setting.key


def test_texts_lead_to_actions_and_never_to_a_terminal() -> None:
    commands = re.compile(rf"musicctl (-|({'|'.join(COMMANDS.names())})\b)")
    used = set()
    for setting in ALL:
        texts = " ".join((setting.label, setting.help, setting.danger))
        assert not commands.search(texts), setting.key
        used.add("count_plays" if callable(setting.action) else setting.action)
    assert "undo" in used and used <= {"", *ACTIONS}


def test_texts_that_name_a_file_or_a_folder_say_so() -> None:
    named = re.compile(r"(cookies|_dir|\.dir|_file|\.config|whisper_\w+)$")
    assert {s.key for s in ALL if s.path} == {s.key for s in ALL if named.search(s.key)}
    folders = {s.key for s in ALL if s.path == "folder"}
    assert folders == {s.key for s in ALL if s.key.endswith("dir")} and "paths.tracks_dir" in folders


def test_a_bit_rate_can_be_another_one_and_needs_a_format_that_has_one() -> None:
    rate = now()["download.bitrate"]
    assert [choice["value"] for choice in rate["choices"]] == ["320k", "256k", "192k", "128k"]
    assert rate["needs"] == {"key": "download.format", "values": ("mp3", "opus", "m4a", "ogg")}
    setting = find("download.bitrate")
    assert setting and setting.check("auto", EMPTY) == "auto"


def test_every_secret_that_the_code_asks_for_is_listed() -> None:
    asked = set()
    for path in (ROOT / "musicctl").rglob("*.py"):
        asked |= set(re.findall(r"(?:get|require)_secret\([\"\']([\w.]+)", path.read_text(encoding="utf-8")))
    assert asked == set(SECRETS)


def test_values_and_where_they_come_from() -> None:
    """What holds without the setting may depend on others."""
    settings = now(
        '[download]\nformat = "OPUS"\n[tagging]\nauto_lyrics = false\n[sync]\nmpd_playlists_dir = "~/x"\n'
    )
    assert (
        settings["download.format"]["value"] == "opus" and settings["download.format"]["origin"] == "config"
    )
    assert settings["lyrics.after_sync"]["default"] is False and now()["lyrics.after_sync"]["default"] is True
    assert settings["sinks.mpd.enabled"]["value"] is True and now()["sinks.mpd.enabled"]["value"] is False
    assert now()["recommend.suggestions"]["default"] is None
    assert now()["sinks.folder.format"]["needs"] == {"key": "sinks.folder.enabled", "values": (True,)}


def test_choices_say_what_can_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """A player that is set is in the list, also when it cannot be used."""
    monkeypatch.setattr("shutil.which", lambda name: "/bin/mpv" if name == "mpv" else None)
    monkeypatch.setattr(choices, "NOT_HERE", ("cliamp",))
    monkeypatch.setattr(choices, "no_symlinks", lambda: "not allowed")
    settings = now('[play]\nplayer = "winamp"\n[lastfm]\nuser = "me"\n')
    players = {c["value"]: c for c in settings["play.player"]["choices"]}
    assert players[""]["usable"] and players["mpv"]["usable"]
    assert (players["vlc"]["usable"], players["vlc"]["here"], players["vlc"]["why"]) == (
        False,
        True,
        "VLC is not installed",
    )
    assert not players["cliamp"]["here"] and "this system" in players["cliamp"]["why"]
    assert not players["winamp"]["usable"]
    sources = {c["value"]: c for c in settings["history.source"]["choices"]}
    assert (
        next(iter(sources)) == "all" and sources["lastfm"]["usable"] and not sources["listenbrainz"]["usable"]
    )
    assert not sources["cliamp"]["here"]
    modes = {c["value"]: c["why"] for c in settings["sync.link_mode"]["choices"]}
    assert modes == {"hardlink": "", "symlink": "not allowed", "m3u": ""}


def test_what_plugins_add_is_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(PLAYERS, "tapedeck", ["tapedeck", "{file}"])
    monkeypatch.setitem(FORMATS._items, "tape", M3U)
    monkeypatch.setitem(REMOTES._items, "tapeserver", object())
    settings = now()
    assert "tapedeck" in [c["value"] for c in settings["play.player"]["choices"]]
    assert "tapedeck" in settings["watch.players"]["value"]
    assert "tape" in [c["value"] for c in settings["sinks.folder.format"]["choices"]]
    lists = options(EMPTY)["lists"]
    assert [c["value"] for c in lists["remotes"]] == ["ytmusic", "jellyfin", "subsonic", "tapeserver"]
    assert "YouTube Music" in [c["label"] for c in lists["remotes"]]
    assert "tape" in [c["value"] for c in lists["playlist_files"]]
    assert [c["value"] for c in lists["push_privacy"]] == ["PRIVATE", "UNLISTED", "PUBLIC"]


def test_no_secret_is_told(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = sandbox / "config.toml"
    text = config.read_text(encoding="utf-8")
    config.write_text(
        text + '\n[spotify]\nclient_secret = "hunter2"\n[sinks.subsonic]\nurl = "http://me:hunter2@host/"\n'
        '[listenbrainz]\napi_url = "https://me:hunter2@host/"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("MUSICCTL_LASTFM_API_KEY", "hunter2")
    for flags in (["--json"], []):
        assert main(["-c", str(config), *flags, "config", "options"]) == 0
    printed = capsys.readouterr().out
    assert "hunter2" not in printed
    data = json.loads(printed[: printed.index("\n}\n") + 2])["data"]
    secrets = {it["key"]: (it["set"], it["origin"]) for it in data["secrets"]}
    assert secrets["lastfm.api_key"] == (True, "environment") and secrets["spotify.client_secret"] == (
        True,
        "config",
    )
    assert secrets["jellyfin.token"] == (False, "")


@pytest.mark.parametrize(
    ("key", "value", "stored"),
    [
        ("download.format", "opus", "opus"),
        ("download.format", "OPUS", "opus"),
        ("sync.link_mode", "Symlink", "symlink"),
        ("play.player", "vlc", "vlc"),
        ("play.player", "", ""),
        ("history.source", "lastfm", "lastfm"),
        ("recommend.daily_size", "200", 200),
        ("watch.players", '["spotify"]', ["spotify"]),
        ("download.audio_providers", '["newtube"]', ["newtube"]),
        ("lyrics.line_sources", '["NetEase"]', ["netease"]),
        ("sinks.device.transcode", "opus 96k", "opus 96k"),
        ("sinks.device.transcode", "", ""),
        ("sinks.tapedeck.enabled", "true", True),
        ("tagging.auto_lyrics", "false", False),
    ],
)
def test_set_takes(sandbox: Path, key: str, value: str, stored: Any) -> None:
    config = sandbox / "config.toml"
    assert main(["-c", str(config), "config", "set", key, value]) == 0
    node = tomllib.loads(config.read_text(encoding="utf-8"))
    for part in key.split("."):
        node = node[part]
    assert node == stored


@pytest.mark.parametrize(
    ("key", "value", "says"),
    [
        ("download.format", "tape", "mp3, opus, flac, m4a, ogg, wav"),
        ("play.player", "winamp", "mpv, cliamp, vlc, audacious"),
        ("history.source", "radio", "listenbrainz"),
        ("recommend.daily", "always", "ask, auto, off"),
        ("recommend.daily_size", "201", "from 1 to 200"),
        ("recommend.daily_keep", "0", "from 1 to 7"),
        ("tagging.max_genres", "0", "1 or more"),
        ("recommend.daily_size", "many", "a whole number"),
        ("lyrics.word_sources", '["lrclib"]', "netease"),
        ("sinks.device.transcode", "tape 5k", "opus 128k"),
        ("sinks.ytmusic.privacy", "secret", "PRIVATE, UNLISTED, PUBLIC"),
        ("sinks", "x", "key by key"),
    ],
)
def test_set_says_what_is_allowed(
    sandbox: Path, capsys: pytest.CaptureFixture[str], key: str, value: str, says: str
) -> None:
    config = sandbox / "config.toml"
    before = config.read_bytes()
    assert main(["-c", str(config), "config", "set", key, value]) == 2
    assert says in capsys.readouterr().err and config.read_bytes() == before


def test_a_number_without_an_upper_limit() -> None:
    setting = find("tagging.max_genres")
    assert isinstance(setting, Setting) and setting.check(10**6, EMPTY) == 10**6


def test_ogg_has_another_name_in_ytdlp() -> None:
    from musicctl.core.naming import AUDIO_EXTENSIONS
    from musicctl.download.ytdlp import AUDIO_FORMATS

    assert AUDIO_FORMATS["ogg"] == "vorbis" and {f".{name}" for name in AUDIO_FORMATS} == AUDIO_EXTENSIONS


def test_every_setting_is_in_a_document() -> None:
    texts = [(ROOT / name).read_text(encoding="utf-8") for name in ("SPEC.md", "docs/GUIDE.md", "README.md")]
    words = set(re.findall(r"\w+", "\n".join([*texts, example_text()])))
    assert [setting.key for setting in ALL if setting.key.rpartition(".")[2] not in words] == []


def test_every_setting_is_in_one_group() -> None:
    placed = [name for group in GROUPS for s in group.sections for name in items(s, definitions())]
    assert sorted(placed) == sorted([*definitions(), *(part.name for part in PARTS)])


def test_the_rare_ones_are_the_last_of_their_section() -> None:
    for group in GROUPS:
        for section in group.sections:
            rare = [known.advanced for name in items(section, definitions()) if (known := find(name))]
            assert rare == sorted(rare), section.title


def test_names_say_what_is_in_a_group() -> None:
    names = [group.name for group in GROUPS]
    assert len(names) == len(set(names)) <= 12 and not {"Advanced", "More", "Other", "General"} & set(names)


def test_what_people_call_a_setting_belongs_to_one_that_there_is() -> None:
    assert set(CALLED) <= {*definitions(), *(part.name for part in PARTS)}


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        (["dark", "mode"], "gui.brightness"),
        (["colours"], "gui.accent"),
        (["folder"], "folders"),
        (["login"], "logins"),
        (["SCROBBLE"], "counting"),
        (["download.bitrate"], "download.bitrate"),
        (["last.fm", "api", "key"], "secrets"),
        (["play", "on", "the", "phone"], "phone"),
    ],
)
def test_options_are_found_by_words(
    sandbox: Path, capsys: pytest.CaptureFixture[str], wanted: list[str], found: str
) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "--json", "config", "options", *wanted]) == 0
    data = json.loads(capsys.readouterr().out)["data"]
    named = [it["key"] for it in data["settings"]] + [it["name"] for it in data["parts"]]
    assert found in named and len(named) < 40
    assert sorted(named) == sorted(name for g in data["groups"] for s in g["sections"] for name in s["items"])


def found_by(wanted: str) -> list[str]:
    found = narrowed(options(EMPTY), wanted)
    return [name for group in found["groups"] for section in group["sections"] for name in section["items"]]


@pytest.mark.parametrize(("typed", "known", "fit"), SEARCH["rule"])
def test_words_fit_when_they_begin_so_or_have_one_wrong_letter(typed: str, known: str, fit: str) -> None:
    assert (begins(typed, known), begins(typed, known, near=True)) == (fit == "exact", fit != "no")


def test_words_that_people_use_lead_to_what_they_mean() -> None:
    assert not [(typed, item) for typed, item in SEARCH["leads"] if item not in found_by(typed)]
    assert {typed: found_by(typed) for typed in SEARCH["only"]} == SEARCH["only"]
    assert not any(found_by(typed) for typed in SEARCH["nothing"])


def test_each_key_and_password_is_found_by_its_name() -> None:
    for key, secret in SECRETS.items():
        assert "secrets" in found_by(key) and "secrets" in found_by(secret.label), key


def test_switches_of_players_say_what_they_are_without_keys_of_the_config() -> None:
    switches = [it for key, it in now().items() if re.fullmatch(r"sinks\.\w+\.enabled", key)]
    assert switches and not [it["key"] for it in switches if re.search(r"\w\.\w+_\w", it["help"])]
    assert not {"Playlists for device", "Playlists for folder"} & {it["label"] for it in switches}


def test_the_steps_for_windows_name_the_switch_as_it_is() -> None:
    [label] = [part.label for part in PARTS if part.name == "counting"]
    assert f"\u201c{label}\u201d" in (ROOT / "docs" / "WINDOWS.md").read_text(encoding="utf-8")


def test_more_words_only_go_with_options(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = ["-c", str(sandbox / "config.toml"), "config"]
    assert main([*config, "set", "play.player", "mpv", "hidden-word"]) != 0
    said = capsys.readouterr()
    assert "hidden-word" not in said.out + said.err


def test_the_command_has_the_groups_in_order_and_says_when_nothing_is_found(
    sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = str(sandbox / "config.toml")
    assert main(["-c", config, "config", "options"]) == 0
    printed = capsys.readouterr().out
    assert [line for line in printed.splitlines() if line[:1].strip()] == [group.name for group in GROUPS]
    assert main(["-c", config, "config", "options", "xqzt"]) == 0
    assert "No setting is found by: xqzt" in capsys.readouterr().out


def test_the_guide_has_the_groups_in_order() -> None:
    guide = (ROOT / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    rows = re.findall(
        r"^\| \*\*(.+?)\*\* \| (.+?) \|$", guide.partition("### The settings\n")[2], re.MULTILINE
    )
    assert rows == [(group.name, " · ".join(s.title for s in group.sections)) for group in GROUPS]
