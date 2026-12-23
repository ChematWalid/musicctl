"""musicctl's mpv on a session bus of its own: what desktops see, and what media keys do."""

from __future__ import annotations

import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1

from musicctl.core.config import MusicConfig
from musicctl.platform.media import INTERFACE, OBJECT, OWN_NAME, bus_players
from musicctl.services import player_settings
from musicctl.services.control import Status, act, pause_others, status
from musicctl.services.player import started_players
from tests.conftest import NAMES, SONG_SECONDS, executable, wait_for
from tests.test_real_mpv import run, until

if sys.platform != "linux":
    pytest.skip("MPRIS is for Linux", allow_module_level=True)

from musicctl.services.mpris_server.translation import NO_TRACK, SECOND, to_mpris

TOOLS = {name: shutil.which(name) for name in ("dbus-daemon", "busctl", "playerctl")}
# Without service files: nothing of the user's can be started through it.
BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/>
  </policy>
</busconfig>
"""
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


# ---- The translation ------------------------------------------------------------------

PLAYING = Status("mpv", "playing", "Alpha", "One", "First", "A b.mp3", 1.5, 200.0, 40, True, True, False)


def plain(meta: dict[str, Any]) -> dict[str, Any]:
    return {name: value.value for name, value in meta.items()}


def test_what_plays_in_the_words_of_mpris() -> None:
    found = to_mpris(PLAYING, Path("/x"), Path("/c/é.png"))
    meta = plain(found.pop("Metadata"))
    assert found == {
        "PlaybackStatus": "Playing",
        "LoopStatus": "None",
        "Shuffle": False,
        "Volume": 0.4,
        "CanGoNext": True,
        "CanGoPrevious": True,  # to the beginning of the first song
        "CanPlay": True,
        "CanPause": True,
        "CanSeek": True,
    }
    assert meta.pop("mpris:trackid").startswith("/org/musicctl/track/")
    assert meta == {
        "mpris:length": 200 * SECOND,
        "mpris:artUrl": "file:///c/%C3%A9.png",
        "xesam:title": "One",
        "xesam:artist": ["Alpha"],
        "xesam:album": "First",
        "xesam:url": "file:///x/A%20b.mp3",
    }


@pytest.mark.parametrize(
    ("now", "name", "value"),
    [
        (Status("mpv", "paused"), "PlaybackStatus", "Paused"),
        (Status(), "PlaybackStatus", "Stopped"),
        (Status(), "CanPlay", False),
        (Status("mpv", "playing"), "Volume", 1.0),
        (Status("mpv", "playing", has_next=False), "CanGoNext", False),
        (Status("mpv", "playing", shuffle="smart"), "Shuffle", True),
        (Status("mpv", "playing", repeat="all"), "LoopStatus", "Playlist"),
        (Status("mpv", "playing", repeat="one"), "LoopStatus", "Track"),
    ],
)
def test_a_status_as_a_property(now: Status, name: str, value: object) -> None:
    assert to_mpris(now, Path("/x"))[name] == value


def test_unknown_things_are_left_out() -> None:
    assert plain(to_mpris(Status(), Path("/x"))["Metadata"]) == {"mpris:trackid": NO_TRACK}
    assert plain(to_mpris(Status("mpv", "playing", title="A"), Path("/x"))["Metadata"]).keys() == {
        "mpris:trackid",
        "xesam:title",
    }


# ---- On a bus -------------------------------------------------------------------------


@pytest.fixture
def bus(mix: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """`mix` with a session bus of its own; never the one of the user."""
    if not (TOOLS["dbus-daemon"] and TOOLS["busctl"]):
        pytest.skip("needs dbus-daemon and busctl")
    for name, tool in TOOLS.items():
        if tool:
            (mix / "bin" / name).symlink_to(tool)
    socket = Path(os.environ["XDG_RUNTIME_DIR"]) / "private-bus"
    config = mix / "bus.conf"
    config.write_text(BUS_CONFIG.format(socket=socket))
    command = [str(TOOLS["dbus-daemon"]), f"--config-file={config}", "--nofork", "--print-address"]
    with (
        (mix / "bus.log").open("w") as log,
        subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log, text=True) as daemon,
    ):
        assert daemon.stdout
        address = daemon.stdout.readline().strip()
        assert address.startswith(f"unix:path={socket}"), "not the private bus"
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
        assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == address
        yield mix
        daemon.terminate()


def names() -> list[str]:
    done = subprocess.run(["busctl", "--user", "--json=short", "--acquired", "list"], capture_output=True)
    return [row["name"] for row in json.loads(done.stdout)]


def call(*args: str, member: str = "call", interface: str = INTERFACE) -> subprocess.CompletedProcess[str]:
    command = ["busctl", "--user", "--json=short", member, OWN_NAME, OBJECT, interface, *args]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def prop(name: str) -> Any:
    done = call(name, member="get-property")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)["data"]


def play(sandbox: Path, *args: str) -> None:
    assert run(sandbox, "-q", "play", "Mix", "--background", *args) == 0
    [log] = Path(os.environ["XDG_RUNTIME_DIR"]).rglob("media-keys.log")
    wait_for(lambda: OWN_NAME in names(), alive=lambda: bool(bridges(log.parent)))
    assert log.read_text() == ""


def log_of(cfg: MusicConfig) -> str:
    [started] = started_players(cfg)
    return (started.folder.parent / "media-keys.log").read_text()


def test_media_keys_control_the_music(bus: Path, cfg: MusicConfig) -> None:
    play(bus)
    assert prop("PlaybackStatus") == "Playing"
    assert call("PlayPause").returncode == 0
    assert status(cfg).state == "paused"  # from here the time stands still, however long a call takes
    wait_for(lambda: prop("PlaybackStatus") == "Paused")
    assert call("Next").returncode == 0 and status(cfg).title == "Two"
    wait_for(lambda: prop("Metadata")["xesam:title"]["data"] == "Two")
    assert call("Seek", "x", str(50 * SECOND)).returncode == 0
    assert 48 < (status(cfg).position or 0) < 52 and 48 * SECOND < prop("Position") < 52 * SECOND
    assert call("Previous").returncode == 0  # to its beginning
    now = status(cfg)
    assert now.title == "Two" and (now.position or 0) < 3
    assert call("Play").returncode == 0 and status(cfg).state == "playing"
    assert call("Stop").returncode == 0  # it answers, although it ends
    assert started_players(cfg) == []
    wait_for(lambda: OWN_NAME not in names())


def test_the_desktop_finds_the_icon(bus: Path) -> None:
    play(bus)
    done = call("DesktopEntry", member="get-property", interface="org.mpris.MediaPlayer2")
    name = json.loads(done.stdout)["data"]
    assert (Path(__file__).parent.parent / "gui" / "assets" / f"{name}.desktop").is_file()


def test_what_a_desktop_can_set(bus: Path, cfg: MusicConfig) -> None:
    play(bus, "--shuffle=smart")
    assert call("Volume", "d", "0.4", member="set-property").returncode == 0
    assert status(cfg).volume == 40 and player_settings.load(cfg.state_dir).volume == 40
    assert call("Shuffle", "b", "true", member="set-property").returncode == 0
    assert status(cfg).shuffle == "smart"  # random already
    assert call("Shuffle", "b", "false", member="set-property").returncode == 0
    assert status(cfg).shuffle == "off"
    assert call("LoopStatus", "s", "Track", member="set-property").returncode == 0
    assert status(cfg).repeat == "one"
    wait_for(lambda: (prop("Volume"), prop("Shuffle"), prop("LoopStatus")) == (0.4, False, "Track"))
    assert "LoopStatus is" in call("LoopStatus", "s", "Twice", member="set-property").stderr
    assert log_of(cfg) == ""


def test_a_position_for_another_song_is_ignored(bus: Path, cfg: MusicConfig) -> None:
    play(bus)
    assert call("Pause").returncode == 0
    song = prop("Metadata")["mpris:trackid"]["data"]
    for track, seconds in ((NO_TRACK, 60), (song, SONG_SECONDS + 5), (song, -1)):
        assert call("SetPosition", "ox", "--", track, str(seconds * SECOND)).returncode == 0
        assert (status(cfg).position or 0) < 20
    assert call("SetPosition", "ox", song, str(60 * SECOND)).returncode == 0
    assert (status(cfg).position or 0) > 58


def test_next_on_the_last_song_is_no_error_on_the_bus(bus: Path, cfg: MusicConfig) -> None:
    play(bus, "--start", str(len(NAMES)))
    wait_for(lambda: prop("CanGoNext") is False)
    assert call("Next").returncode == 0
    assert status(cfg).title == "Three"


def test_changes_are_announced_but_not_the_time_that_passes(bus: Path, cfg: MusicConfig) -> None:
    play(bus)
    with (bus / "signals").open("w") as output:
        match = f"--match=type='signal',path='{OBJECT}'"
        monitor = subprocess.Popen(["busctl", "--user", "--json=short", match, "monitor"], stdout=output)
        try:
            wait_for(lambda: "became a monitor" in (bus / "bus.log").read_text())
            time.sleep(1.5)  # in which nothing may happen
            assert (bus / "signals").read_text() == ""
            act(cfg, "seek", 60)

            def signals() -> list[dict[str, Any]]:
                lines = (bus / "signals").read_text().splitlines()
                return [json.loads(line) for line in lines]

            [seeked] = wait_for(signals)
            assert seeked["member"] == "Seeked" and seeked["payload"]["data"][0] >= 59 * SECOND
            act(cfg, "pause")
            wait_for(lambda: len(signals()) == 2)
            interface, changed, _invalid = signals()[1]["payload"]["data"]
            assert interface == INTERFACE
            assert changed == {"PlaybackStatus": {"type": "s", "data": "Paused"}}
        finally:
            monitor.terminate()
            monitor.wait()


def test_the_player_is_not_counted_twice(bus: Path, cfg: MusicConfig) -> None:
    play(bus)
    assert bus_players(["mpv", "musicctl"]) == []
    [started] = started_players(cfg)
    pause_others(cfg, {started.pid})
    assert status(cfg).state == "playing"


def test_the_bridge_leaves_when_mpv_is_on_the_bus_itself(bus: Path, cfg: MusicConfig) -> None:
    """The plugin mpv-mpris, played by a script that has the bus know the name as that of mpv's process."""
    # A process keeps its id and its connection when it becomes mpv.
    mpv = bus / "bin" / "mpv"
    real = mpv.with_name("real-mpv")
    mpv.rename(real)
    mpv.write_text(
        f"#!{sys.executable}\nimport asyncio, os, sys\n"
        "from dbus_fast.aio import MessageBus\n"
        "async def main():\n"
        "    bus = await MessageBus().connect()\n"
        "    await bus.request_name('org.mpris.MediaPlayer2.mpv')\n"
        "    os.set_inheritable(bus._fd, True)\n"
        f"    os.execv('{real}', ['{real}', *sys.argv[1:]])\n"
        "asyncio.run(main())\n"
    )
    executable(mpv)
    assert run(bus, "-q", "play", "Mix", "--background") == 0
    [started] = started_players(cfg)
    assert "org.mpris.MediaPlayer2.mpv" in names()
    wait_for(lambda: not bridges(started.folder))
    assert OWN_NAME not in names() and log_of(cfg) == ""


def bridges(folder: Path) -> list[int]:
    """The processes that offer the player with these files, or those of the players in `folder`."""
    found = []
    for process in Path("/proc").glob("[0-9]*"):
        try:
            words = (process / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        offered = any(Path(os.fsdecode(word)).is_relative_to(folder) for word in words)
        if b"musicctl.services.mpris_server" in words and offered:
            found.append(int(process.name))
    return found


def test_the_bridge_lives_as_long_as_the_player(bus: Path, cfg: MusicConfig) -> None:
    play(bus)
    [first] = started_players(cfg)
    [bridge] = bridges(first.folder)
    play(bus)
    [second] = started_players(cfg)
    wait_for(lambda: not bridges(first.folder) and OWN_NAME in names())
    assert bridge not in bridges(second.folder)
    os.killpg(second.pid, signal.SIGKILL)  # not even then it stays
    wait_for(lambda: not bridges(second.folder))


def test_the_newest_player_gets_the_keys_and_then_the_one_before(bus: Path, cfg: MusicConfig) -> None:
    play(bus)
    codes: list[int] = []
    command = ("-q", "list Mix | where title:Three | play")
    terminal = threading.Thread(target=lambda: codes.append(run(bus, *command)))
    terminal.start()
    wait_for(lambda: len(started_players(cfg)) == 2)
    wait_for(lambda: prop("Metadata").get("xesam:title", {}).get("data") == "Three")
    assert call("Stop").returncode == 0
    terminal.join()
    assert codes == [0]
    wait_for(lambda: prop("Metadata")["xesam:title"]["data"] == "One")
    assert prop("PlaybackStatus") == "Paused"


def test_music_plays_without_the_bridge(bus: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={bus}/gone")
    assert run(bus, "-q", "play", "Mix", "--background") == 0
    wait_for(lambda: "Media keys do not reach the player" in log_of(cfg))
    assert status(cfg).state == "playing"


def test_without_a_session_bus_no_bridge_is_started(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    [started] = started_players(cfg)
    assert not (started.folder.parent / "media-keys.log").exists()
    assert status(cfg).state == "playing"


@pytest.mark.skipif(not TOOLS["playerctl"], reason="needs playerctl")
def test_playerctl_shows_the_song_and_its_cover(bus: Path, cfg: MusicConfig) -> None:
    def playerctl(*args: str) -> str:
        done = subprocess.run(["playerctl", *args], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    song = bus / "Tracks" / f"{NAMES[0]}.mp3"
    tags = ID3()
    tags.add(TPE1(text="أ"))
    tags.add(TIT2(text="Uno"))
    tags.add(TALB(text="Eins"))
    tags.add(APIC(mime="image/png", type=3, data=PNG))
    tags.save(song)
    play(bus)
    assert playerctl("-l") == "musicctl"
    until(cfg, lambda now: now.title == "Uno")
    wait_for(lambda: playerctl("metadata", "title") == "Uno")
    assert playerctl("metadata", "artist") == "أ" and playerctl("metadata", "album") == "Eins"
    assert int(playerctl("metadata", "mpris:length")) > 0
    cover = playerctl("metadata", "mpris:artUrl").removeprefix("file://")
    assert Path(cover).read_bytes() == PNG
    playerctl("next")
    assert status(cfg).title == "Two"
    playerctl("play-pause")
    assert status(cfg).state == "paused"
