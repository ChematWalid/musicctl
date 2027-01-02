"""Shell completion offers what each argument takes, as it is in the library now."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import pytest

from tarab.cli import build_parser, main
from tarab.commands.completion import attach_completers
from tarab.commands.completion_values import KINDS
from tarab.core.config import MusicConfig
from tarab.smart.tags import Tags

NOTHING = {
    "a number": {
        *("activity limit", "history limit", "play start", "recommend size", "search limit", "serve port"),
        *("show lines", "slice random_n", "stats top", "tag max", "update after", "wrapped year"),
    },
    "a number to compare with": {
        *("list filter field duration", "list filter field plays", "list filter field last_played"),
        *("list filter field added", "list filter field bitrate"),
    },
    "text that only the user knows": {
        *(
            "add query",
            "auth finish",
            "config more",
            "list filter field lyrics",
            "lyrics language",
            "lyrics lines",
            "lyrics text",
            "play url",
        ),
        *("recommend tag", "recommend keep_as", "serve host", "setup find_artist", "slice range_spec"),
        *("smart rule", "sync playlist", "theme other", "theme was", "theme name", "timer at"),
        *("update version", "completion words"),
    },
}
"""Arguments that offer nothing, and why."""


def arguments() -> dict[str, argparse.Action]:
    parser = build_parser()
    attach_completers(parser)
    [commands] = [it for it in parser._actions if isinstance(it, argparse._SubParsersAction)]
    found: dict[str, argparse.Action] = {}
    seen: set[int] = set()
    for name, command in commands.choices.items():
        if id(command) not in seen:
            found |= {f"{name} {it.dest}": it for it in command._actions if it.nargs != 0 and not it.choices}
        seen.add(id(command))
    return {name: it for name, it in found.items() if not name.endswith(" lock_timeout")}


def test_each_argument_offers_something_or_has_a_reason() -> None:
    silent = {name for name, it in arguments().items() if not getattr(it, "complete", None)}
    assert silent == set().union(*NOTHING.values()), "Give it a kind in completion.py, or a reason here"


@pytest.fixture
def offers(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]):  # type: ignore[no-untyped-def]
    songs = [
        Tags(
            artist="Juno Reed",
            artists=("Juno Reed",),
            title="Tide",
            album="Harbour",
            genre="Dream Pop",
            year=1995,
        ),
        Tags(artist="ليل", artists=("ليل",), title="بحر", genre="Rai", more_genres=("Pop",)),
        Tags(artist="Odd Lots", artists=("Odd Lots",), title='"Ok"\nthen', album='"Kiln"'),
    ]
    stored = {f"{it.artist} - {number}.mp3": asdict(it) for number, it in enumerate(songs)}
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    (cfg.state_dir / "tags_cache.json").write_text(json.dumps(stored), encoding="utf-8")

    def ask(kind: str, *words: str) -> list[str]:
        capsys.readouterr()
        line = ["-c", str(cfg.path), "--json", "completion", "values", kind, "--", "tarab", *words]
        assert main(line) == 0
        found: list[str] = json.loads(capsys.readouterr().out)["data"]
        return found

    return ask


@pytest.mark.parametrize(
    ("kind", "words", "expected"),
    [
        ("artists", ["artist", ""], ["Juno Reed", "Odd Lots", "ليل"]),
        ("genres", ["list", "--genre", ""], ["Dream Pop", "Pop", "Rai"]),
        ("songs", ["like", ""], ["Juno Reed - 0.mp3", "Odd Lots - 2.mp3", "ليل - 1.mp3"]),
        ("titles", ["slice", "--match", ""], ["Tide", "بحر"]),
        ("years", ["list", "--year", ""], ["1995"]),
        ("scripts", ["list", "--script", ""], ["arabic", "latin"]),
        ("filter", ["list", "-w", "genre:d"], ['genre:"Dream Pop"']),
        ("filter", ["list", "-w", 'genre:"Dream P'], ['genre:"Dream Pop"']),
        ("filter", ["list", "-w", "'plays:0 (genre:r"], ["plays:0 (genre:Rai"]),
        ("filter", ["list", "-w", "pla"], ["playlist:", "plays:", "plays<", "plays>"]),
        ("filter", ["list", "-w", "liked:"], ["liked:no", "liked:yes"]),
        ("filter", ["list", "-w", "album:"], ["album:Harbour"]),
        (
            "program",
            ["query", 'from "Road Trip" where artist:"Ju'],
            ['from "Road Trip" where artist:"Juno Reed"'],
        ),
        ("program", ["query", 'files "Juno'], ['files "Juno Reed - 0.mp3"']),
        ("program", ["query", "list Gym | add Juno"], []),
        ("setting_values", ["config", "set", "watch.enabled", ""], []),
        ("setting_values", ["config", "set", "library.add_to", ""], ["bottom", "top"]),
        ("setting_values", ["config", "set", "sync.link_mode", ""], ["hardlink", "m3u", "symlink"]),
        ("player_values", ["player", "repeat", ""], ["all", "off", "one"]),
        ("player_values", ["player", "seek", ""], []),
        ("origins", ["play", "--source", "artist:"], ["artist:Juno Reed", "artist:Odd Lots", "artist:ليل"]),
        ("weekdays", ["recommend", "dismiss", ""], []),
    ],
)
def test_values(offers, kind: str, words: list[str], expected: list[str]) -> None:  # type: ignore[no-untyped-def]
    assert offers(kind, *words) == expected


def test_songs_of_the_playlist_that_was_named(offers, cfg: MusicConfig) -> None:  # type: ignore[no-untyped-def]
    cfg.playlists_dir.mkdir(parents=True, exist_ok=True)
    text = "#EXTM3U\n#EXTINF:0,Juno Reed - Tide\n../Tracks/Juno Reed - 0.mp3\n"
    (cfg.playlists_dir / "Road Trip.m3u8").write_text(text, encoding="utf-8")
    assert offers("songs_of_playlist", "remove", "road trip", "") == ["Juno Reed - 0.mp3"]
    assert offers("songs_of_playlist", "remove", "") == []


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_works_in_a_new_library(offers, cfg: MusicConfig, kind: str) -> None:  # type: ignore[no-untyped-def]
    (cfg.state_dir / "tags_cache.json").unlink()
    assert isinstance(offers(kind, "undo", ""), list)


@pytest.mark.parametrize("shell", ["zsh", "bash"])
def test_the_script_has_no_mistake_and_knows_all_kinds(
    shell: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["completion", shell]) == 0
    script = capsys.readouterr().out
    assert all(f"_tarab_{kind}()" in script for kind in KINDS)
    if program := shutil.which(shell):
        (tmp_path / "script").write_text(script, encoding="utf-8")
        subprocess.run([program, "-n", "script"], check=True, cwd=tmp_path)


def test_what_belongs_to_values_is_refused_elsewhere() -> None:
    assert main(["completion", "values"]) == 2
    assert main(["completion", "zsh", "songs"]) == 2
