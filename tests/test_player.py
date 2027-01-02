"""`tarab player` and background playback, with a fake mpv (real socket) and a fake busctl."""

from __future__ import annotations

import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.errors import TarabError
from tarab.formats.m3u import M3U
from tarab.server import Service
from tarab.services import control, player_settings, queue
from tarab.services.control import LastTrackError, Status, act, follow, last, status
from tarab.services.modes import set_mode
from tarab.services.place import SHUFFLES, begin
from tarab.services.player import started_players
from tarab.services.shuffle import drawer
from tests.conftest import OTHER_PLAYERS, executable, private

MPV = """#!{python}
import json, os, socket, sys, threading
options = dict(a[2:].split("=", 1) for a in sys.argv[1:] if "=" in a)
tracks = [x for x in open(options["playlist"]).read().splitlines() if x[:1] != "#"]
if "Broken" in tracks[0] or not os.path.isabs(options["playlist"]):
    print("[ipc_0] Read error", "Could not open audio device", sep="\\n")
    sys.exit(2)
base = os.path.dirname(options["playlist"])
state = {{"pause": False, "time-pos": 1.0, "duration": 200.0, "volume": 100.0, "seekable": True}}
at = 0
if sys.platform == "win32":
    from multiprocessing.connection import Listener
    listener = Listener(options["input-ipc-server"], "AF_PIPE")
    accept = listener.accept
    def requests(client):
        while True:
            yield from client.recv_bytes().decode().splitlines()
    send = lambda client, data: client.send_bytes(data)
else:
    server = socket.socket(socket.AF_UNIX)
    server.bind(options["input-ipc-server"])
    server.listen()
    accept = lambda: server.accept()[0]
    requests = lambda client: client.makefile()
    send = lambda client, data: client.sendall(data)
def answer(name, *args):
    global at
    if name == "get_property":
        path = os.path.join(base, tracks[at])
        known = state | {{"playlist-pos": at, "playlist-count": len(tracks), "path": path, "media-title": os.path.basename(path), "metadata": {{}}}}
        return known.get(args[0])
    if name == "set_property":
        state[args[0]] = args[1]
    elif name == "cycle":
        state["pause"] = not state["pause"]
    elif name == "observe_property":
        pass
    elif name == "seek":
        state["time-pos"] = args[0]
    else:
        new = at + (1 if name == "playlist-next" else -1)
        if not 0 <= new < len(tracks):
            raise ValueError
        at, state["time-pos"] = new, 1.0
def serve(client):
    for line in requests(client):
        request = json.loads(line)
        if request["command"][0] == "quit":
            os._exit(request["command"][1])
        send(client, b'{{"event": "property-change"}}\\n')
        try:
            reply = {{"error": "success", "data": answer(*request["command"])}}
        except ValueError:
            reply = {{"error": "error running command"}}
        send(client, json.dumps(reply | {{"request_id": request.get("request_id")}}).encode() + b"\\n")
while True:
    threading.Thread(target=serve, args=[accept()], daemon=True).start()
"""

BUSCTL = """#!{python}
import json, pathlib, sys, time
file = pathlib.Path("{folder}/bus.json")
bus, args = json.loads(file.read_text()), sys.argv[1:]
if "monitor" in args:
    time.sleep(60)
elif "list" in args:
    keys = ("name", "pid", "connection")
    print(json.dumps([{{k: p[k] for k in keys}} for p in bus["players"]]))
else:
    connection, _object, interface, method, *rest = args[args.index("--") + 1 :]
    player = next(p for p in bus["players"] if p["connection"] == connection)
    props = player["props"]
    if method == "GetAll":
        print(json.dumps({{"data": [props]}}))
        sys.exit()
    bus["calls"].append([connection, method, *rest])
    if player.get("broken"):
        sys.exit("Pause is refused")
    if method in ("Play", "Pause", "Stop"):
        props["PlaybackStatus"]["data"] = {{"Play": "Playing", "Pause": "Paused", "Stop": "Stopped"}}[method]
    elif method == "SetPosition":
        props["Position"]["data"] = int(rest[-1])
    elif method == "Set":
        value = {{"d": float, "b": lambda x: x == "true", "s": str}}[rest[-2]](rest[-1])
        props[rest[2]] = {{"data": value}}
    file.write_text(json.dumps(bus))
"""


VLC = """#!{python}
import json, os, pathlib, signal, sys
signal.signal(signal.SIGTERM, lambda *_: sys.exit())
file = pathlib.Path("{folder}/bus.json")
bus = json.loads(file.read_text())
songs = [x for x in open(sys.argv[-1]).read().splitlines() if x[:1] != "#"]
bus["players"][0]["pid"] = os.getpid()
bus["players"][0]["props"]["PlaybackStatus"]["data"] = "Playing"
bus["players"][0]["props"]["Metadata"]["data"]["xesam:url"] = {{"data": "file://" + songs[0]}}
file.write_text(json.dumps(bus))
signal.pause()
"""


OFF: dict[str, Any] = {"shuffle": "off", "shuffle_modes": SHUFFLES, "repeat": "off"}


def play_in_background(cfg: MusicConfig, player: str, text: str, start: int = 1, seconds: float = 0) -> None:
    place = begin(M3U.loads(text), start, "off", lambda mode, songs: [])
    control.play_in_background(cfg, player, replace(place, seconds=seconds))


def script(path: Path, text: str) -> None:
    path.write_text(text)
    executable(path)


@pytest.fixture
def players(sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """
    Directory with a fake `mpv` in PATH; playlist Mix holds Alpha and Beta.

    The paths of sockets must be short.
    """
    bindir = sandbox / "bin"
    bindir.mkdir()
    script(bindir / "mpv", MPV.format(python=sys.executable))
    runtime = tempfile.mkdtemp(prefix="mc")
    monkeypatch.setenv("XDG_RUNTIME_DIR", runtime)
    monkeypatch.setenv("PATH", str(bindir))
    for name in ("Alpha - One", "Beta - Two"):
        assert (
            run(sandbox, "-q", "add", str(sandbox / "Tracks" / f"{name}.mp3"), "-p", "Mix", "--at", "end")
            == 0
        )
    yield bindir
    for player in started_players(cfg):
        player.terminate()
    shutil.rmtree(runtime)


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def bus(bindir: Path, **states: str) -> Any:
    """Put a fake busctl in PATH; returns a function that reads the calls the players got."""
    if sys.platform == "win32":
        pytest.skip(OTHER_PLAYERS)
    players = []
    for i, (name, state) in enumerate(states.items(), 1):
        meta = {
            "mpris:trackid": f"/track/{i}",
            "mpris:length": 100_000_000,
            "xesam:title": f"Öne {i}",
            "xesam:artist": ["Älpha"],
        }
        props = {
            "PlaybackStatus": state,
            "Metadata": {k: {"data": v} for k, v in meta.items()},
            "Position": 5_000_000,
            "Volume": 0.5,
            "CanSeek": name != "radio",
            "CanGoNext": False,
            "Shuffle": False,
            "LoopStatus": "None",
        }
        if name == "radio":
            del props["Volume"], props["Shuffle"], props["LoopStatus"]
        players.append(
            {
                "name": f"org.mpris.MediaPlayer2.{name}",
                "pid": 2**30 + i,
                "connection": f":1.{i}",
                "props": {k: {"data": v} for k, v in props.items()},
            }
        )
    file = bindir / "bus.json"
    file.write_text(json.dumps({"players": players, "calls": []}))
    script(bindir / "busctl", BUSCTL.format(python=sys.executable, folder=bindir))
    return lambda: json.loads(file.read_text())["calls"]


def wait_for(condition: Any) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_background_mpv_is_controlled_through_its_socket(
    players: Path, sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """It survives its parent. A seek stops before the end, where the next song starts."""
    assert run(sandbox, "--json", "play", "Mix", "--background") == 0
    assert json.loads(capsys.readouterr().out)["data"] == {"player": "mpv"}
    [started] = started_players(cfg)
    if sys.platform != "win32":
        assert os.getsid(started.pid) == started.pid != os.getsid(0)
    assert started.owns(started.pid) and not started.owns(os.getpid()) and private(started.folder)
    assert run(sandbox, "--json", "player") == 0
    assert json.loads(capsys.readouterr().out)["data"] == {
        "player": "mpv",
        "state": "playing",
        "artist": "Alpha",
        "title": "One",
        "album": None,
        "file": "Alpha - One.mp3",
        "position": 1.0,
        "duration": 200.0,
        "volume": 100,
        "can_seek": True,
        "has_next": True,
        "has_previous": False,
        "muted": False,
        "shuffle": "off",
        "shuffle_modes": ["off", "on", "smart"],
        "repeat": "off",
        "queue_version": None,
        "source": None,
        "url": None,
        "preview": False,
        "artists": ["Alpha"],
        "album_artist": None,
        "liked": False,
    }
    assert act(cfg, "pause").state == act(cfg, "pause").state == "paused"
    assert (act(cfg, "toggle").state, act(cfg, "toggle").state) == ("playing", "paused")
    assert act(cfg, "resume").state == "playing"
    assert act(cfg, "seek", 50).position == 50
    assert act(cfg, "seek", -2, relative=True).position == 48
    assert act(cfg, "seek", -500, relative=True).position == 0
    assert act(cfg, "seek", 500).position == 199
    assert act(cfg, "volume", 30).volume == 30
    assert act(cfg, "next").title == "Two"
    with pytest.raises(LastTrackError) as end:
        act(cfg, "next")
    assert end.value.status.title == "Two"
    assert act(cfg, "previous").title == "One"
    assert run(sandbox, "-n", "player", "stop") == 0 and started.alive
    assert act(cfg, "stop") == replace(Status(), volume=30, **OFF)
    assert not started.alive and not started.folder.exists()


def test_temporary_playlist_lives_as_long_as_the_player(
    players: Path, sandbox: Path, cfg: MusicConfig
) -> None:
    """
    The second one replaces the first. Nobody waits for its end: who looks cleans up, also after a kill
    that leaves nobody else to do it.
    """
    assert run(sandbox, "-q", "list Mix | play --background") == 0
    [first] = started_players(cfg)
    assert "Beta - Two.mp3" in (first.folder / "Selection.m3u8").read_text()
    assert run(sandbox, "-q", "list Mix | limit 1 | play --background") == 0
    [second] = started_players(cfg)
    assert second != first and not first.folder.exists()
    if sys.platform == "win32":
        second.kill()
        wait_for(lambda: started_players(cfg) == [])
        assert not second.folder.exists()
        return
    mpv = int(Path(f"/proc/{second.pid}/task/{second.pid}/children").read_text())
    os.kill(mpv, signal.SIGKILL)
    wait_for(lambda: not second.folder.exists())
    play_in_background(cfg, "mpv", (sandbox / "Playlists" / "Mix.m3u8").read_text())
    [third] = started_players(cfg)
    os.killpg(third.pid, signal.SIGKILL)
    wait_for(lambda: not third.alive)
    assert started_players(cfg) == [] and not third.folder.exists()


def test_a_player_has_time_to_save_its_place(
    players: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = MPV.format(python=sys.executable).replace(
        "os._exit(", "time.sleep(2); open(os.path.join(base, '..', 'saved'), 'w').close(); os._exit("
    )
    text = text.replace("import json, os,", "import json, os, signal, time,").replace(
        "at = 0\n",
        "at = 0\ndef late(*_):\n    time.sleep(2); open(os.path.join(base, '..', 'saved'), 'w').close(); os._exit(4)\n"
        "signal.signal(signal.SIGTERM, late)\n",
        1,
    )
    script(players / "mpv", text)
    play_in_background(cfg, "mpv", "/x/A.mp3\n")
    [started] = started_players(cfg)
    started.terminate()
    assert (started.folder.parent / "saved").exists() and not started.alive


def test_a_player_that_does_not_start_is_an_error(
    players: Path, sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the bus nobody could control it."""
    with pytest.raises(TarabError, match=r"^mpv did not start playing: Could not open audio device$"):
        play_in_background(cfg, "mpv", "/Broken.mp3\n")
    script(
        players / "mpv",
        "#!/bin/sh\nexec sleep 30\n" if sys.platform == "win32" else "#!/bin/sh\nexec /bin/sleep 30\n",
    )
    monkeypatch.setattr(control.start, "START_SECONDS", 0.3)
    with pytest.raises(TarabError, match="did not start playing"):
        play_in_background(cfg, "mpv", "/a.mp3\n")
    assert started_players(cfg) == []
    for file in players.glob("mpv*"):
        file.unlink()
    assert run(sandbox, "play", "Mix", "--background", "--player", "mpv") == 2
    script(players / "vlc", "#!/bin/sh\nexit 0\n")
    with pytest.raises(TarabError, match=r"busctl|in the background here"):
        play_in_background(cfg, "vlc", "/a.mp3\n")


def test_foreign_players_are_controlled_over_mpris_and_never_killed(players: Path, cfg: MusicConfig) -> None:
    """Our player is preferred to another one that plays."""
    calls = bus(players, audacious="Paused", vlc="Playing", radio="Playing")
    assert status(cfg) == Status(
        *("vlc", "playing", "Älpha", "Öne 2"),
        position=5.0,
        duration=100.0,
        volume=50,
        can_seek=True,
        has_next=False,
        shuffle="off",
        shuffle_modes=("off", "on"),
        repeat="off",
        artists=("Älpha",),
    )
    assert status(cfg, "audacious").state == "paused"
    assert status(cfg, "cliamp") == Status()
    assert act(cfg, "pause").state == "paused"
    assert act(cfg, "seek", 7, relative=True).position == 12
    assert act(cfg, "volume", 80).volume == 80
    with pytest.raises(LastTrackError):
        act(cfg, "next", name="vlc")
    with pytest.raises(TarabError, match="radio has no volume control"):
        act(cfg, "volume", 10, name="radio")
    with pytest.raises(TarabError, match="radio cannot seek"):
        act(cfg, "seek", 10, name="radio")
    with pytest.raises(TarabError, match="cliamp is not running"):
        act(cfg, "pause", name="cliamp")
    assert act(cfg, "stop", name="vlc").state == "stopped"
    assert [(c[0], c[1]) for c in calls()] == [(":1.2", m) for m in ("Pause", "SetPosition", "Set", "Stop")]
    play_in_background(cfg, "mpv", "/x/Other.mp3\n")
    ours = status(cfg)
    assert (ours.player, ours.title, ours.file) == ("mpv", "Other.mp3", None)


def test_players_without_options_for_it_begin_and_go_on_like_mpv(players: Path, cfg: MusicConfig) -> None:
    calls = bus(players, vlc="Paused")
    script(players / "vlc", VLC.format(python=sys.executable, folder=players))
    player_settings.update(cfg.state_dir, volume=40, repeat="all")
    songs = [cfg.tracks_dir / f"{name}.mp3" for name in ("Alpha - One", "Beta - Two", "Gamma - Three")]
    play_in_background(cfg, "vlc", "".join(f"{song}\n" for song in songs), 2, 30)
    assert [(c[1], c[-1]) for c in calls()] == [
        ("Set", "0.4"),
        ("SetPosition", "30000000"),
        ("Set", "Playlist"),
    ]
    assert status(cfg).file == "Beta - Two.mp3"
    act(cfg, "seek", 50)
    act(cfg, "stop")
    now = last(cfg)
    assert now and (now.title, now.position, now.has_next, now.has_previous) == ("Two", 50, True, True)


def test_modes_of_foreign_players(players: Path, cfg: MusicConfig) -> None:
    """The settings of a player that is not ours are not kept."""
    bus(players, vlc="Playing", radio="Paused")
    draw = drawer(lambda: pytest.fail("not asked"))
    assert [set_mode(cfg, "repeat", "", draw).repeat for _ in range(3)] == ["all", "one", "off"]
    assert [set_mode(cfg, "shuffle", "", draw).shuffle for _ in range(2)] == ["on", "off"]
    for mode, value, name, why in [
        ("shuffle", "smart", "vlc", "Smart shuffle needs mpv"),
        ("mute", "", "vlc", "Mute needs mpv"),
        ("repeat", "all", "radio", "radio cannot repeat"),
        ("repeat", "all", "cliamp", "cliamp is not running"),
    ]:
        with pytest.raises(TarabError, match=why):
            set_mode(cfg, mode, value, draw, name)
    assert player_settings.load(cfg.state_dir).repeat is None
    with pytest.raises(TarabError, match="The queue needs mpv"):
        queue.read(cfg)


def test_modes_are_kept_for_later_when_nothing_plays(cfg: MusicConfig) -> None:
    draw = drawer(lambda: pytest.fail("not asked"))
    assert set_mode(cfg, "shuffle", "", draw) == Status(shuffle="on", shuffle_modes=SHUFFLES, repeat="off")
    assert set_mode(cfg, "repeat", "one", draw) == Status(shuffle="on", shuffle_modes=SHUFFLES, repeat="one")
    with pytest.raises(TarabError, match="No player"):
        set_mode(cfg, "mute", "on", draw)


def test_starting_playback_pauses_every_other_player(
    players: Path, sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    Neither the paused one nor the browser is asked. One that is not installed is refused; the other plays
    in the foreground.
    """
    calls = bus(players, vlc="Playing", audacious="Paused", cliamp="Playing", firefox="Playing")
    assert run(sandbox, "--json", "play", "Mix", "--background") == 0
    assert json.loads(capsys.readouterr().out)["meta"]["warnings"] == []
    assert calls() == [[":1.1", "Pause"], [":1.3", "Pause"]]
    assert status(cfg).player == "mpv" and status(cfg, "vlc").state == "paused"
    calls = bus(players, vlc="Playing")
    assert run(sandbox, "-q", "list Mix | play --background") == 0
    assert calls() == [[":1.1", "Pause"]]
    calls = bus(players, vlc="Playing")
    script(players / "mpv", "#!/bin/sh\nexit 7\n")
    assert run(sandbox, "-n", "play", "Mix") == 0 and calls() == []
    assert run(sandbox, "play", "Mix", "--player", "audacious") == 2 and calls() == []
    assert run(sandbox, "play", "Mix") == 7
    assert calls() == [[":1.1", "Pause"]]


def test_resuming_pauses_the_others_and_pausing_does_not(players: Path, cfg: MusicConfig) -> None:
    play_in_background(cfg, "mpv", "/x/A.mp3\n")
    calls = bus(players, vlc="Playing", audacious="Playing")
    assert act(cfg, "toggle").state == "paused" and act(cfg, "volume", 40).volume == 40
    assert calls() == []
    assert act(cfg, "toggle").state == "playing"
    assert calls() == [[":1.1", "Pause"], [":1.2", "Pause"]]
    assert act(cfg, "resume", name="vlc").state == "playing"
    assert status(cfg, "mpv").state == "paused" and len(started_players(cfg)) == 1
    assert calls()[2:] == [[":1.1", "Play"]]


@pytest.mark.parametrize("action", ["next", "previous"])
def test_going_to_another_track_pauses_the_others(players: Path, cfg: MusicConfig, action: str) -> None:
    play_in_background(cfg, "mpv", "/x/A.mp3\n/x/B.mp3\n/x/C.mp3\n")
    if action == "previous":
        act(cfg, "next")
    calls = bus(players, vlc="Playing")
    assert act(cfg, action).state == "playing"
    assert calls() == [[":1.1", "Pause"]]


def test_an_mpv_of_another_library_is_paused_not_replaced(players: Path, cfg: MusicConfig) -> None:
    other = replace(cfg, state_dir=cfg.state_dir.with_name("state2"))
    play_in_background(other, "mpv", "/x/B.mp3\n")
    try:
        play_in_background(cfg, "mpv", "/x/A.mp3\n")
        assert (status(other).state, status(cfg).state) == ("paused", "playing")
        assert len(started_players(other)) == len(started_players(cfg)) == 1
    finally:
        for player in started_players(other):
            player.terminate()


def test_a_player_that_refuses_to_pause_is_reported(
    players: Path, sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    bus(players, vlc="Playing", cliamp="Playing")
    file = players / "bus.json"
    data = json.loads(file.read_text())
    data["players"][0]["broken"] = True
    file.write_text(json.dumps(data))
    assert run(sandbox, "--json", "play", "Mix", "--background") == 0
    [warning] = json.loads(capsys.readouterr().out)["meta"]["warnings"]
    assert warning == "vlc may still be playing: vlc did not accept pause: Pause is refused"
    assert (status(cfg).player, status(cfg, "cliamp").state) == ("mpv", "paused")


def test_a_player_that_ignores_a_command_is_an_error(
    players: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stand-in does not know `PlayPause`."""
    bus(players, vlc="Playing")
    monkeypatch.setattr(control.actions, "REACT_SECONDS", 0.1)
    with pytest.raises(TarabError, match="vlc did not react to toggle"):
        act(cfg, "toggle")


@pytest.mark.parametrize(
    "args",
    [
        ("seek",),
        ("seek", "x"),
        ("seek", "nan"),
        ("volume", "101"),
        ("volume", "-1"),
        ("pause", "3"),
        ("shuffle", "x"),
        ("repeat", "all", "one"),
        ("queue", "x"),
        ("queue", "jump"),
        ("queue", "move", "1", "x"),
        ("queue", "move", "1"),
        ("queue", "remove"),
    ],
)
def test_bad_values_are_usage_errors(sandbox: Path, args: tuple[str, ...]) -> None:
    assert run(sandbox, "player", *args) == 2


def test_nothing_running_is_a_status(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(sandbox, "--json", "player", "status") == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert (data["player"], data["state"]) == (None, "stopped")
    assert run(sandbox, "player", "pause") == 1


def test_serve_plays_only_in_the_background(players: Path, sandbox: Path, cfg: MusicConfig) -> None:
    """Nobody can pick there."""
    service = Service(sandbox / "config.toml")
    for reply in (service.command(["play", "Mix"]), service.query("list Mix | play")):
        assert "needs a terminal" in reply["error"]["message"]
    assert service.command(["play", "--background"])["error"]["exit_code"] == 2
    assert service.command(["play", "Mix", "--background"])["data"] == {"player": "mpv"}
    reply = service.query("list Mix | limit 1 | play --background")
    assert reply["data"]["actions"] == [{"action": "play", "player": "mpv", "tracks": 1}]
    assert service.command(["player", "seek", "-10"])["data"]["position"] == 0
    assert service.command(["player", "stop"])["data"]["state"] == "stopped"


def test_modes_changed_while_nothing_plays_are_reported(cfg: MusicConfig) -> None:
    stopped = threading.Event()
    states = follow(lambda: cfg, stopped)
    assert next(states).shuffle == "off"
    threading.Timer(
        0.1, set_mode, (cfg, "shuffle", "smart", drawer(lambda: pytest.fail("not asked")))
    ).start()
    began = time.monotonic()
    assert next(states).shuffle == "smart"
    assert time.monotonic() - began < 3
    stopped.set()


def test_follow_reports_changes_only(players: Path, cfg: MusicConfig) -> None:
    seen: list[Status] = []
    stopped = threading.Event()

    def collect() -> None:
        seen.extend(follow(lambda: cfg, stopped))

    thread = threading.Thread(target=collect)
    thread.start()
    try:
        wait_for(lambda: len(seen) == 1)
        play_in_background(cfg, "mpv", "/x/A.mp3\n")
        wait_for(lambda: len(seen) == 2)
        act(cfg, "seek", 90)
        wait_for(lambda: len(seen) == 3)
        act(cfg, "stop")
        wait_for(lambda: len(seen) == 4)
    finally:
        stopped.set()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert [(s.player, s.position) for s in seen] == [(None, None), ("mpv", 1.0), ("mpv", 90), (None, None)]
