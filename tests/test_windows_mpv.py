"""mpv as people have it on Windows: `mpv.exe` and `mpv.com` themselves, and a home that is not in English."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import BinaryIO

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.services.control import act, last, status
from musicctl.services.player import started_players
from tests.conftest import NAMES, REAL_MPV, SONG_SECONDS, silent, wait_for

if sys.platform != "win32":
    pytest.skip("mpv.exe is for Windows", allow_module_level=True)
if REAL_MPV is None:
    pytest.skip("needs mpv", allow_module_level=True)


@pytest.fixture
def home(sandbox: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MusicConfig]:
    """A library in `Zoë حب`, and an mpv with settings of its own that makes no sound."""
    folder = tmp_path / "Zoë حب"
    folder.mkdir()
    for name in ("Tracks", "Playlists"):
        (sandbox / name).rename(folder / name)
    text = (sandbox / "config.toml").read_text(encoding="utf-8")
    (folder / "config.toml").write_text(text.replace(sandbox.as_posix(), folder.as_posix()), encoding="utf-8")
    (folder / "mpv").mkdir()
    (folder / "mpv" / "mpv.conf").write_text("ao=null\n", encoding="utf-8")
    monkeypatch.setenv("MPV_HOME", str(folder / "mpv"))
    monkeypatch.setenv("LOCALAPPDATA", str(folder / "AppData" / "Local"))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.setenv("PATH", str(Path(str(REAL_MPV)).parent))
    cfg = load_config(folder / "config.toml")
    for name in NAMES:
        song = cfg.tracks_dir / f"{name}.mp3"
        silent(song, SONG_SECONDS)
        assert run(cfg, "add", str(song), "-p", "حب") == 0
    yield cfg
    for player in started_players(cfg):
        player.terminate()


def opened(path: Path) -> BinaryIO | None:
    """None in the moment in which mpv replaces it."""
    try:
        return path.open("rb")
    except (PermissionError, FileNotFoundError):
        return None


def run(cfg: MusicConfig, *args: str) -> int:
    return main(["-c", str(cfg.path), "-q", *args])


def test_the_music_goes_on_after_the_command_and_is_there_again_after_a_stop(home: MusicConfig) -> None:
    """A virus scanner has the file like this for a moment."""
    command = [sys.executable, "-m", "musicctl", "-c", str(home.path), "-q"]
    subprocess.run([*command, "play", "حب", "--background", "--start", "2"], check=True, timeout=60)
    [started] = started_players(home)
    assert started.owns(started.pid) and not started.owns(os.getpid())
    assert (status(home).title, status(home).file) == ("Two", "Beta - Two.mp3")
    act(home, "seek", 40)
    with wait_for(partial(opened, home.state_dir / "last_played.json")):
        stopping = threading.Thread(target=act, args=(home, "stop"))
        stopping.start()
        time.sleep(0.5)
    stopping.join()
    assert not started.alive and not started.folder.exists()
    waiting = last(home)
    assert waiting and waiting.title == "Two" and 38 < (waiting.position or 0) < 45


def test_in_the_terminal_a_stop_from_elsewhere_is_no_failure(home: MusicConfig) -> None:
    """
    This ends the program for the terminal, and the mpv that it started. Windows ends the two one after
    the other.
    """
    codes: list[int] = []
    thread = threading.Thread(target=lambda: codes.append(run(home, "play", "حب")))
    thread.start()
    wait_for(lambda: status(home).state == "playing", thread.is_alive)
    [started] = started_players(home)
    assert Path(str(shutil.which("mpv"))).suffix.lower() == ".com"
    started.kill()
    thread.join(timeout=20)
    wait_for(lambda: not started.alive)
    assert codes == [0] and started_players(home) == []


def test_what_mpv_says_is_told(home: MusicConfig, capsys: pytest.CaptureFixture[str]) -> None:
    (home.tracks_dir.parent / "mpv" / "mpv.conf").write_text("ao=wasapi\naudio-device=wasapi/none\n")
    for song in home.tracks_dir.iterdir():
        song.write_bytes(b"no music")
    capsys.readouterr()
    assert run(home, "play", "حب", "--background") == 1
    said = capsys.readouterr().err
    assert "mpv did not start playing: " in said and started_players(home) == []
