"""`musicctl setup`: page by page for the window, and all questions in the terminal."""

from __future__ import annotations

import io
import json
import os
import tomllib
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core import config as config_module
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.toml import set_key
from musicctl.platform.folders import music
from musicctl.platform.posix.programs import INSTALLERS as POSIX
from musicctl.platform.windows.programs import INSTALLERS as WINDOWS
from musicctl.services import setup, timers
from tests.conftest import on_linux


@pytest.fixture
def home(monkeypatch: pytest.MonkeyPatch) -> Path:
    """A computer without musicctl: no config, and some songs in the music folder."""
    folder = Path(os.environ["HOME"])
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", folder / ".config/musicctl/config.toml")
    monkeypatch.setattr(config_module, "LEGACY_CONFIG_PATH", folder / ".config/spotify-sync/config.toml")
    album = folder / "Music" / "Mira Vale" / "Coast"
    album.mkdir(parents=True)
    (album / "Mira Vale - Shore.mp3").write_bytes(b"shore")
    return folder


def ask(capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["--json", "setup", *args]) == 0
    data: dict[str, Any] = json.loads(capsys.readouterr().out)["data"]
    return data


def test_page_by_page(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """It only looked. The library in it does not count."""
    first = ask(capsys)
    assert first["needed"] and first["library"]["songs"]["problem"] == ""
    assert first["suggested"]["folder"] == str(home / "Music" / "musicctl") and first["suggested"]["free"] > 0
    assert first["found"] == [{"folder": str(home / "Music"), "songs": 1, "size": 5}]
    assert {it["name"]: it["on"] for it in first["choices"]} == dict.fromkeys(setup.CHOICES)
    assert {it["service"] for it in first["logins"]} == {"spotify", "ytmusic"}
    assert not list(home.glob(".config/*")) and not (home / "Music" / "musicctl").exists()

    second = ask(capsys, "--folder", first["suggested"]["folder"])
    assert not second["needed"] and second["library"]["songs"]["exists"]
    looked = ask(capsys, "--look", str(home / "Music"))["looked"]
    assert looked["songs"] == 1
    third = ask(capsys, "--add", str(home / "Music"), "--how", "move")
    assert third["added"]["added"] == 1 and third["library"]["songs"]["items"] == 1
    assert third["found"][0]["songs"] == 0
    last = ask(capsys, "--daily", "on", "--recommendations", "off")
    assert {it["name"]: it["on"] for it in last["choices"]} == {
        "count_plays": None,
        "daily": True,
        "recommendations": False,
    }
    cfg = load_config()
    assert cfg.section("recommend") == {"daily": "auto", "suggestions": False}
    assert (cfg.tracks_dir / "Mira Vale - Shore.mp3").read_bytes() == b"shore"


def test_an_old_config_stays_where_it_is(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    old = home / ".config" / "spotify-sync" / "config.toml"
    old.parent.mkdir(parents=True)
    old.write_text("# mine\n")
    ask(capsys, "--folder", str(home / "Songs"))
    assert old.read_text(encoding="utf-8").startswith("# mine\n")
    assert load_config().path == old and load_config().tracks_dir == home / "Songs" / "Tracks"
    assert not (home / ".config" / "musicctl").exists()


def test_counting_plays_is_the_timer(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    on = []
    monkeypatch.setattr(timers, "enable", lambda cfg, name: on.append(name))
    monkeypatch.setattr(timers, "disable", lambda cfg, name: on.remove(name))
    monkeypatch.setattr(timers, "status", lambda cfg, name: timers.TimerStatus(name, name in on))
    assert ask(capsys, "--count-plays", "on")["choices"][0]["on"] is True
    assert ask(capsys, "--count-plays", "off")["choices"][0]["on"] is False


def test_programs_are_written_as_their_makers_do(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("shutil.which", lambda *_, **__: None)
    assert main(["-c", str(cfg.path), "setup"]) == 0
    said = capsys.readouterr().out
    assert "spotDL: missing, for" in said and "FFmpeg: missing, for" in said


def test_programs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    there: set[str] = {"mpv", "apt", "uv"}
    monkeypatch.setattr("shutil.which", lambda name, path=None: f"/bin/{name}" if name in there else None)
    monkeypatch.setattr(setup, "INSTALLERS", POSIX)
    found = {it["name"]: it for it in setup.programs()}
    assert found["mpv"]["found"] and found["mpv"]["steps"] == []
    assert [it["title"] for it in setup.programs()] == ["mpv", "yt-dlp", "spotDL", "FFmpeg"]
    assert all(it["update"] is None for it in found.values()), "nothing that ages is there"
    assert found["ffmpeg"]["steps"] == ["sudo apt install ffmpeg"]
    assert found["yt-dlp"]["steps"] == ["uv tool install yt-dlp"]
    there.remove("uv")
    found = {it["name"]: it for it in setup.programs()}
    assert found["spotdl"]["steps"] == ["sudo apt install pipx", "pipx install spotdl"]
    there.clear()
    assert all(it["steps"] == [] and it["page"].startswith("https://") for it in setup.programs())
    monkeypatch.setattr(setup, "INSTALLERS", WINDOWS)
    there.add("winget")
    steps = {it["name"]: it["steps"] for it in setup.programs()}
    assert steps["mpv"] == ["winget install --id shinchiro.mpv"]
    assert steps["spotdl"] == ["winget install --id astral-sh.uv", "uv tool install spotdl"]
    there.remove("winget")
    there.add("powershell")
    without = {it["name"]: it["steps"] for it in setup.programs()}
    assert without["mpv"] == ["musicctl setup --install mpv"]
    assert (
        without["yt-dlp"][1:] == ["uv tool install yt-dlp"] and without["yt-dlp"][0] == without["spotdl"][0]
    )
    steps["uv"] = without["spotdl"][:1]
    guide = Path(__file__).parent.parent.joinpath("docs", "WINDOWS.md").read_text(encoding="utf-8")
    assert [step for each in steps.values() for step in each if step not in guide] == []


@on_linux("Windows is asked itself")
def test_music_folder_of_the_desktop(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    (home / ".config").mkdir()
    dirs = home / ".config" / "user-dirs.dirs"
    dirs.write_text('XDG_MUSIC_DIR="$HOME/Musik"\n')
    assert music() == home / "Musik"
    dirs.write_text('XDG_MUSIC_DIR="/data/music"\n')
    assert music() == Path("/data/music")


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def answer(monkeypatch: pytest.MonkeyPatch, *lines: str) -> int:
    monkeypatch.setattr("sys.stdin", Terminal("".join(f"{line}\n" for line in lines)))
    return main(["setup"])


def test_questions_in_the_terminal(home: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    """Enter keeps everything."""
    assert (
        answer(
            monkeypatch,
            "",
            str(home / "nowhere"),
            str(home / "Music"),
            "x",
            str(home / "Music"),
            "c",
            "Jazz, Folk",
            "",
            "y",
            "",
        )
        == 0
    )
    said = capsys.readouterr().out
    assert "There is no folder" in said and "1 song found" in said and "mpv: missing" in said
    cfg = load_config()
    assert (
        cfg.tracks_dir == home / "Music" / "musicctl" / "Tracks" and len(list(cfg.tracks_dir.iterdir())) == 1
    )
    liked = {"genres": ["Jazz", "Folk"]}
    assert cfg.section("recommend") == liked | {"daily": "auto", "suggestions": False}
    assert answer(monkeypatch, *[""] * 6) == 0
    assert load_config().raw == cfg.raw


def test_the_terminal_does_not_begin_anew_either(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = home / ".config" / "musicctl" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f'[paths]\ntracks_dir = "{home.as_posix()}/disk/Tracks"\n')
    assert answer(monkeypatch, "") == 1
    assert not (home / "disk").exists()


def test_input_that_ends(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert answer(monkeypatch, "") == 1
    assert load_config().tracks_dir.is_dir()


def test_a_path_of_windows_in_the_config() -> None:
    r"""Its backslashes come out as they went in: `\\n` and `\\U` mean something in TOML."""
    for path in (r"C:\Users\new\Music\musicctl\Tracks", r"\\server\share\\u0041"):
        text = set_key("# mine\n[paths]\n", ("paths", "tracks_dir"), path)
        assert tomllib.loads(text) == {"paths": {"tracks_dir": path}}
