"""Players in the media controls of Windows, with a real mpv that the user started."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError
from musicctl.history.mpris import MPRIS
from musicctl.services import listening
from musicctl.services.control import act, status
from musicctl.services.player import started_players
from tests.conftest import REAL_MPV, SONG_SECONDS, silent, wait_for

if sys.platform != "win32":
    pytest.skip("the media controls of Windows", allow_module_level=True)
if REAL_MPV is None:
    pytest.skip("needs mpv", allow_module_level=True)

from musicctl.platform.ipc import address
from musicctl.platform.windows import media
from musicctl.platform.windows.players import _quit


@pytest.fixture
def theirs(tmp_path: Path) -> Iterator[subprocess.Popen[bytes]]:
    """
    An mpv that musicctl did not start, with two songs and no sound.

    A player that is killed would stay in the media controls for a while.
    """
    songs = [tmp_path / f"{name}.wav" for name in ("a", "b")]
    for song in songs:
        silent(song, SONG_SECONDS)
    pipe = address(tmp_path)
    options = ["--no-config", "--ao=null", "--no-video", "--force-window=no", "--idle=no"]
    player = subprocess.Popen(
        [str(REAL_MPV), *options, "--force-media-title=Öne", f"--input-ipc-server={pipe}", *map(str, songs)]
    )
    try:
        wait_for(lambda: media.bus_players(["mpv"]), alive=lambda: player.poll() is None)
        yield player
    finally:
        assert _quit(pipe)
        player.wait()
        wait_for(lambda: not media.bus_players(["mpv"]))


@pytest.mark.parametrize(
    ("program", "name"),
    [
        ("mpv.exe", "mpv"),
        ("C:\\Program Files\\VideoLAN\\VLC\\vlc.exe", "vlc"),
        ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "spotify"),
    ],
)
def test_the_short_name_of_a_program(program: str, name: str) -> None:
    assert media._name(program) == name


def test_it_is_shown_and_controlled(cfg: MusicConfig, theirs: subprocess.Popen[bytes]) -> None:
    now = wait_for(lambda: s if (s := status(cfg)).state == "playing" and s.title and s.duration else None)
    assert (now.player, now.title, now.volume) == ("mpv", "Öne", None)
    assert now.duration == pytest.approx(SONG_SECONDS, abs=1) and now.can_seek
    assert act(cfg, "pause").state == "paused"
    assert act(cfg, "seek", 40).position == pytest.approx(40, abs=3)
    assert act(cfg, "resume").state == "playing"
    act(cfg, "next")
    wait_for(lambda: (status(cfg).position or 0) < 5 and status(cfg).state == "playing")
    with pytest.raises(MusicctlError, match="mpv has no volume control"):
        act(cfg, "volume", 30)


def test_what_it_plays_is_counted_and_a_player_of_ours_only_once(
    sandbox: Path, cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rule is scaled down, so that the test does not listen for 50 seconds."""
    song = tmp_path / "Artist - Song.wav"
    silent(song, SONG_SECONDS)
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "mpv.cmd").write_text(f'@"{REAL_MPV}" --no-config --ao=null %*\n', encoding="utf-8")
    monkeypatch.setenv("PATH", str(folder))
    assert main(["-c", str(cfg.path), "-q", "add", str(song), "-p", "Mix"]) == 0
    code = (
        "import sys; from musicctl.services import listening; from musicctl.cli import main; "
        "listening.MAX_NEEDED = 2.0; listening.ANNOUNCE_SECONDS = 0.2; sys.exit(main(sys.argv[1:]))"
    )
    watcher = subprocess.Popen([sys.executable, "-c", code, "-c", str(cfg.path), "watch"])
    try:
        assert main(["-c", str(cfg.path), "-q", "play", "Mix", "--background"]) == 0
        wait_for(media._sessions, alive=lambda: watcher.poll() is None)
        assert media.bus_players(["mpv"]) == []
        [play] = wait_for(lambda: MPRIS.plays(cfg), alive=lambda: watcher.poll() is None)
        assert (play.artist, play.title, play.player) == ("Artist", "Song", "mpv")
    finally:
        watcher.kill()
        watcher.wait()
        for player in started_players(cfg):
            player.terminate()


def test_a_change_wakes_who_follows(cfg: MusicConfig, theirs: subprocess.Popen[bytes]) -> None:
    stopped, woken = threading.Event(), threading.Semaphore(0)
    thread = threading.Thread(target=media.monitor, args=(woken.release, stopped))
    thread.start()
    try:
        assert woken.acquire(timeout=10)
        [player] = media.bus_players(["mpv"])
        player.call("Pause")
        assert woken.acquire(timeout=10)
        assert player.properties()["PlaybackStatus"]["data"] == "Paused"
        assert listening.read_players(["vlc"], cfg.tracks_dir) == {}
    finally:
        stopped.set()
        thread.join()


def test_another_player_is_refused_in_the_background(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = sandbox / "bin"
    folder.mkdir()
    (folder / "vlc.cmd").write_text("@exit /b 0\n")
    monkeypatch.setenv("PATH", str(folder))
    (cfg.playlists_dir / "Mix.m3u8").write_text("#EXTM3U\n../Tracks/Alpha - One.mp3\n")
    args = ["-c", str(cfg.path), "--json", "play", "Mix", "--player", "vlc", "--background"]
    assert main(args) == 2
    answer: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert "cannot play in the background here" in answer["error"]["message"]
    assert os.listdir(folder) == ["vlc.cmd"]
