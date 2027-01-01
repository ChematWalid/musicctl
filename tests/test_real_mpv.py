"""Playback with a real mpv, without sound: volume, previous and next, where a list begins and goes on."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.models import PlaylistEntry
from tarab.platform.players import end
from tarab.server import Service
from tarab.services import control, last_played, player_settings, queue, watch
from tarab.services.control import Status, act, follow, last, status
from tarab.services.listening import Playback
from tarab.services.modes import set_mode
from tarab.services.place import Place, Source, begin
from tarab.services.player import started_players
from tarab.services.shuffle import drawer
from tests.conftest import SONG_SECONDS, silent


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def until(cfg: MusicConfig, reached: Callable[[Status], bool]) -> Status:
    deadline = time.monotonic() + 10
    while not reached(now := status(cfg)):
        assert time.monotonic() < deadline, now
        time.sleep(0.02)
    return now


def test_the_volume_stays_with_the_next_list(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    assert act(cfg, "volume", 40).volume == 40
    assert run(mix, "-q", "list Mix | limit 1 | play --background") == 0
    assert status(cfg).volume == 40


def test_previous_goes_to_the_start_of_the_song_first(mix: Path, cfg: MusicConfig) -> None:
    """On the first song, `previous` leads to its beginning; the second press goes back a song."""
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    act(cfg, "seek", 60)
    now = act(cfg, "previous")
    assert now.title == "One" and (now.position or 0) < 3
    assert act(cfg, "previous").title == "One"
    act(cfg, "next")
    act(cfg, "seek", 60)
    now = act(cfg, "previous")
    assert now.title == "Two" and (now.position or 0) < 3
    assert act(cfg, "previous").title == "One"


def test_who_follows_hears_of_every_restart_however_quick(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    told: list[tuple[float, float]] = []
    stopped = threading.Event()

    def listen() -> None:
        for now in follow(lambda: cfg, stopped):
            told.append((time.monotonic(), now.position or 0))

    def lead() -> float:
        told_at, position = told[-1]
        return position + time.monotonic() - told_at - (status(cfg).position or 0)

    thread = threading.Thread(target=listen)
    thread.start()
    try:
        until(cfg, lambda now: bool(told) and (now.position or 0) > 0)
        for _ in range(4):
            time.sleep(1.2)
            act(cfg, "previous")
        time.sleep(0.6)
        assert abs(lead()) < 1.1
    finally:
        stopped.set()
        thread.join(timeout=5)


def test_next_on_the_last_song_is_no_error(
    mix: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(mix, "-q", "list Mix | limit 1 | play --background") == 0
    capsys.readouterr()
    assert run(mix, "player", "next") == 0
    assert capsys.readouterr().out == "This is the last song.\n"
    assert status(cfg).title == "One"


def test_previous_and_next_when_the_list_repeats(mix: Path, cfg: MusicConfig) -> None:
    [mpv] = (mix / "bin").glob("mpv*")
    mpv.write_text(mpv.read_text().replace("--no-config", "--no-config --loop-playlist=inf"))
    assert run(mix, "-q", "list Mix | limit 2 | play --background --start 2") == 0
    now = status(cfg)
    assert (now.title, now.has_next, now.has_previous) == ("Two", True, True)
    assert act(cfg, "next").title == "One"
    assert act(cfg, "previous").title == "Two"


@pytest.mark.parametrize("text", ["{", "[]", '{"volume": "loud"}', '{"volume": 1e999}'])
def test_a_broken_settings_file_does_not_stop_the_music(mix: Path, cfg: MusicConfig, text: str) -> None:
    """Without a setting, the volume is mpv's own."""
    (cfg.state_dir / player_settings.FILENAME).write_text(text)
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    assert status(cfg).volume == 100
    act(cfg, "volume", 0)
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    assert status(cfg).volume == 0


def test_the_volume_of_mpv_itself_is_kept(mix: Path, cfg: MusicConfig) -> None:
    """The volume is changed as the keys of mpv do it."""
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    [started] = started_players(cfg)
    control.MpvControl(cfg, started).send("volume", 130)
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    assert status(cfg).volume == 100


def test_a_list_begins_at_any_song(mix: Path, cfg: MusicConfig) -> None:
    for words in (["play", "Mix", "--start", "2"], ["list Mix | play --background --start 2"]):
        assert run(mix, "-q", *words, *(["--background"] if len(words) > 1 else [])) == 0
        now = status(cfg)
        assert (now.title, now.has_next, now.has_previous) == ("Two", True, True)
        assert act(cfg, "previous").title == "One"
    for start in ("0", "4", "-1"):
        assert run(mix, "play", "Mix", "--background", f"--start={start}") == 2
        assert run(mix, f"list Mix | play --background --start={start}") == 2
    assert run(mix, "-q", "play", "Mix", "--background", "--shuffle", "--start", "3") == 0
    now = status(cfg)
    assert (now.title, now.has_next, now.has_previous) == ("Three", True, False)


def test_a_song_that_is_there_twice_begins_by_its_place(mix: Path, cfg: MusicConfig) -> None:
    index = mix / "Playlists" / "Mix.m3u8"
    header, info, song, *others = index.read_text().splitlines()
    index.write_text("\n".join([header, info, song, *others, info, song, ""]))
    assert run(mix, "-q", "play", "Mix", "--background", "--start", "4") == 0
    now = status(cfg)
    assert (now.title, now.has_next, now.has_previous) == ("One", False, True)


def test_resume_goes_on_at_the_same_song_and_second(
    mix: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only the first song begins later."""
    assert last(cfg) is None
    assert run(mix, "play", "--resume", "--background") == 1
    assert "nothing to go on with" in capsys.readouterr().err
    assert run(mix, "--json", "player", "last") == 0
    assert json.loads(capsys.readouterr().out)["data"] is None

    assert run(mix, "-q", "play", "Mix", "--background", "--start", "2") == 0
    act(cfg, "volume", 30)
    act(cfg, "seek", 40)
    act(cfg, "stop")
    capsys.readouterr()
    assert run(mix, "--json", "player", "last") == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data.keys() == {*Status.__dataclass_fields__}
    assert 38 < data["position"] < 45
    assert data | {"position": 0} == {
        "player": None,
        "state": "stopped",
        "artist": "Beta",
        "title": "Two",
        "album": None,
        "file": "Beta - Two.mp3",
        "position": 0,
        "duration": data["duration"],
        "volume": 30,
        "can_seek": False,
        "has_next": True,
        "has_previous": True,
        "muted": None,
        "shuffle": "off",
        "shuffle_modes": ["off", "on", "smart"],
        "repeat": "off",
        "queue_version": None,
        "source": {"kind": "playlist", "name": "Mix", "artist": None},
        "url": None,
        "preview": False,
        "artists": ["Beta"],
        "album_artist": None,
        "liked": False,
    }
    assert Service(mix / "config.toml").command(["play", "--resume", "--background"])["ok"]
    now = status(cfg)
    assert now.title == "Two" and 38 < (now.position or 0) < 45
    assert act(cfg, "next").position == pytest.approx(0, abs=2)
    act(cfg, "previous")
    assert act(cfg, "previous").title == "One"
    for more in (["Mix"], ["--start", "1"], ["--shuffle"]):
        assert run(mix, "play", "--resume", "--background", *more) == 2


def test_mpv_keeps_its_place_without_tarab(mix: Path, cfg: MusicConfig) -> None:
    """It ends as at a logout, and mpv seeks to a frame, not to a time. In the end it has played all."""

    def place() -> tuple[str | None, float]:
        now = last(cfg) or Status()
        return now.title, now.position or 0

    assert run(mix, "-q", "play", "Mix", "--background") == 0
    [started] = started_players(cfg)
    mpv = control.MpvControl(cfg, started)
    mpv.send("next", 0)
    until(cfg, lambda now: now.title == place()[0] == "Two" and (now.position or 0) > 0)
    mpv.send("seek", 50)
    mpv.send("pause", 0)
    until(cfg, lambda _: 48 < place()[1] < 52)
    mpv.send("seek", 70)
    started.terminate()
    assert place()[0] == "Two" and place()[1] > 68

    assert run(mix, "-q", "play", "Mix", "--background", "--start", "3") == 0
    [started] = started_players(cfg)
    control.MpvControl(cfg, started).send("seek", SONG_SECONDS - 0.3)
    until(cfg, lambda now: now.player is None and place() == ("One", 0))


SLOW_END = """
mp.add_hook("on_after_end_file", 50, function()
    local later = mp.get_time() + 0.4
    while mp.get_time() < later do end
end)
"""


def test_an_mpv_that_ends_slowly_keeps_the_second(mix: Path, cfg: MusicConfig) -> None:
    """In the meantime it has no song, and so no second."""
    (mix / "slow.lua").write_text(SLOW_END)
    [mpv] = (mix / "bin").glob("mpv*")
    mpv.write_text(mpv.read_text().replace("--no-config", f"--no-config --script={mix / 'slow.lua'}"))
    assert run(mix, "-q", "play", "Mix", "--background", "--start", "2") == 0
    act(cfg, "seek", 40)
    act(cfg, "stop")
    now = last(cfg)
    assert now and now.title == "Two" and 38 < (now.position or 0) < 45


def test_a_killed_mpv_keeps_the_place_of_the_last_seek(mix: Path, cfg: MusicConfig) -> None:
    """The first place may be saved because the list has just begun."""
    assert run(mix, "-q", "play", "Mix", "--background", "--start", "2") == 0
    for second in (40, 70):
        act(cfg, "seek", second)
        until(cfg, lambda _, at=second: at - 2 < ((last(cfg) or Status()).position or 0) < at + 5)
    [started] = started_players(cfg)
    end(started.folder, started.pid, background=True, force=True)
    until(cfg, lambda now: now.player is None)
    now = last(cfg)
    assert now and now.title == "Two" and 68 < (now.position or 0) < 75


def test_resume_leaves_out_files_that_are_gone(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "Mix", "--background", "--start", "2") == 0
    act(cfg, "seek", 40)
    act(cfg, "stop")
    (mix / "Tracks" / "Alpha - One.mp3").unlink()
    now = last(cfg)
    assert now and (now.title, now.has_next, now.has_previous) == ("Two", True, False)
    assert (now.position or 0) > 38
    (mix / "Tracks" / "Beta - Two.mp3").unlink()
    now = last(cfg)
    assert now and (now.title, now.position) == ("Three", 0)
    (mix / "Tracks" / "Gamma - Three.mp3").unlink()
    assert last(cfg) is None
    (cfg.state_dir / last_played.FILENAME).write_text('{"text": 1}')
    assert last(cfg) is None


def test_music_in_the_terminal_is_kept_too(mix: Path, cfg: MusicConfig) -> None:
    player_settings.update(cfg.state_dir, volume=20)
    codes: list[int] = []
    thread = threading.Thread(target=lambda: codes.append(run(mix, "-q", "play", "Mix", "--start", "2")))
    thread.start()
    assert until(cfg, lambda now: now.title == "Two" and now.position is not None).volume == 20
    act(cfg, "seek", 30)
    act(cfg, "stop")
    thread.join(timeout=10)
    assert codes == [0]
    now = last(cfg)
    assert now and now.title == "Two" and (now.position or 0) > 28


def shown(cfg: MusicConfig) -> str:
    """The titles in the queue; the current one in brackets, `+` before what was added."""
    listing = queue.read(cfg)
    assert listing is not None
    place = listing.place
    titles = [("+" if s.id in place.added else "") + s.label.partition(" - ")[2] for s in place.songs]
    titles[place.position - 1] = f"[{titles[place.position - 1]}]"
    return " ".join(titles)


def test_shuffle_goes_on_and_off_without_a_break(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "Mix", "--background", "--start", "2") == 0
    act(cfg, "seek", 40)
    [started] = started_players(cfg)
    before = status(cfg)
    for mode in ("on", "smart", "off"):
        assert run(mix, "-q", "player", "shuffle") == 0
        now = status(cfg)
        assert (now.shuffle, now.title) == (mode, "Two") and 0 <= now.position - before.position < 5  # type: ignore[operator]
        assert now.has_previous is (mode == "off") and now.has_next
    assert shown(cfg) == "One [Two] Three" and started_players(cfg) == [started]
    until(cfg, lambda now: now.queue_version not in (None, before.queue_version))


def test_modes_stay_for_the_next_list_and_after_a_restart(mix: Path, cfg: MusicConfig) -> None:
    """The original order was kept too. The same song does not come again."""
    assert run(mix, "-q", "play", "Mix", "--background", "--shuffle=smart", "--start", "3") == 0
    for words in (["repeat", "all"], ["mute"]):
        assert run(mix, "-q", "player", *words) == 0
    now = status(cfg)
    assert (now.title, now.shuffle, now.repeat, now.muted) == ("Three", "smart", "all", True)
    order = shown(cfg)
    act(cfg, "stop")
    ended = last(cfg)
    assert ended and (ended.shuffle, ended.repeat, ended.has_previous) == ("smart", "all", True)
    assert run(mix, "-q", "play", "--resume", "--background") == 0
    assert shown(cfg) == order
    now = status(cfg)
    assert (now.shuffle, now.repeat, now.muted) == ("smart", "all", True)
    assert run(mix, "-q", "player", "shuffle", "off") == 0
    assert shown(cfg) == "One Two [Three]"
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    assert (status(cfg).shuffle, status(cfg).repeat) == ("off", "all")
    assert run(mix, "-q", "player", "repeat", "one") == 0
    assert act(cfg, "next").title == "Two"


def test_shuffle_changed_while_nothing_plays(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "--shuffle", "Mix", "--background", "--start", "2") == 0
    act(cfg, "stop")
    assert run(mix, "-q", "player", "shuffle", "off") == 0
    assert run(mix, "-q", "play", "--resume", "--background") == 0
    assert shown(cfg) == "One [Two] Three" and status(cfg).shuffle == "off"


def test_the_queue_is_changed_while_music_plays(
    mix: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    What comes is another list now. Refused are the song that plays, one that is gone, and one of another
    player.
    """
    for name in ("Four", "Five"):
        silent(mix / "Tracks" / f"Delta - {name}.mp3", 5)

    def add(title: str, where: str) -> None:
        assert run(mix, "-q", f"search {title} | play --background {where}") == 0

    assert run(mix, "-q", "play", "Mix", "--background", "--start", "2") == 0
    act(cfg, "seek", 40)
    [started] = started_players(cfg)
    add("four", "--queue")
    add("five", "--next")
    add("one", "--next")
    assert shown(cfg) == "One [Two] +Five +One +Four Three"
    assert run(mix, "-q", "player", "queue", "move", "6", "3") == 0
    assert shown(cfg) == "One [Two] +Three +Five +One +Four"
    assert run(mix, "-q", "player", "queue", "undo") == 0
    assert run(mix, "-q", "player", "queue", "remove", "1", "4") == 0
    assert shown(cfg) == "[Two] +Five +Four Three"
    assert run(mix, "-q", "player", "queue", "undo") == 0
    assert shown(cfg) == "One [Two] +Five +One +Four Three"

    capsys.readouterr()
    assert run(mix, "--json", "player", "queue") == 0
    rows = json.loads(capsys.readouterr().out)["data"]
    assert rows[2] == {
        "position": 3,
        "id": rows[2]["id"],
        "file": "Delta - Five.mp3",
        "label": "Delta - Five",
        "artist": "Delta",
        "artists": rows[2]["artists"],
        "title": "Five",
        "duration": rows[2]["duration"],
        "current": False,
        "turn": 1,
        "added": True,
        "source": "Mix",
    }
    assert [r["turn"] for r in rows] == [None, 0, 1, 2, 3, 4]
    before = status(cfg).queue_version
    assert run(mix, "-q", "player", "repeat", "all") == 0
    deadline = time.monotonic() + 5
    while status(cfg).queue_version == before:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    capsys.readouterr()
    assert run(mix, "--json", "player", "queue") == 0
    assert [r["turn"] for r in json.loads(capsys.readouterr().out)["data"]] == [5, 0, 1, 2, 3, 4]
    assert run(mix, "-q", "player", "repeat", "off") == 0
    assert [r["position"] for r in rows if r["current"]] == [2]
    assert run(mix, "player", "queue", "remove", "2") == 2
    assert run(mix, "player", "queue", "jump", "9") == 2
    assert run(mix, "-q", "player", "queue", "remove", rows[2]["id"]) == 0
    assert run(mix, "player", "queue", "jump", rows[2]["id"]) == 2
    assert run(mix, "player", "queue", "jump", "1-1") == 2
    now = status(cfg)
    assert now.title == "Two" and 38 < (now.position or 0) < 60 and started_players(cfg) == [started]

    place = until_saved(cfg, 5)
    assert [s.label for s in place.songs if s.id in place.added] == ["Alpha - One", "Delta - Four"]
    act(cfg, "stop")
    assert run(mix, "-q", "play", "--resume", "--background") == 0
    assert shown(cfg) == "One [Two] +One +Four Three"
    assert run(mix, "-q", "player", "queue", "jump", "4") == 0
    assert status(cfg).title == "Four"
    assert run(mix, "-q", "player", "queue", "clear") == 0
    assert shown(cfg) == "One Two +One [+Four]" and status(cfg).has_next is False


def test_several_songs_of_the_queue_move_with_one_undo(mix: Path, cfg: MusicConfig) -> None:
    assert run(mix, "-q", "play", "Mix", "--background", "--start", "1") == 0
    assert run(mix, "-q", "search one | play --background --queue") == 0
    assert shown(cfg) == "[One] +One Two Three"
    assert run(mix, "-q", "player", "queue", "move", "4", "3", "2") == 0
    assert shown(cfg) == "[One] +Two +Three +One"
    assert run(mix, "player", "queue", "move", "2", "9", "1") == 2
    assert run(mix, "-q", "player", "queue", "undo") == 0
    assert shown(cfg) == "[One] +One Two Three"


def test_music_of_tarab_is_counted_once_with_or_without_the_plugin(
    mix: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name on the bus is as the plugin mpv-mpris has it."""
    on_the_bus: dict[int, Playback] = {}
    monkeypatch.setattr(watch, "read_players", lambda *_: dict(on_the_bus))
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    [(pid, heard)] = watch._heard(cfg, ["mpv"]).items()
    assert (heard.player, heard.artist, heard.title, heard.playing) == ("mpv", "Alpha", "One", True)
    assert heard.duration == SONG_SECONDS and heard.path == str(cfg.tracks_dir / "Alpha - One.mp3")
    assert watch._heard(cfg, ["vlc"]) == {}
    on_the_bus[pid] = heard
    assert watch._heard(cfg, ["mpv"]) == {pid: heard}


def until_saved(cfg: MusicConfig, songs: int) -> Place:
    deadline = time.monotonic() + 5
    while (place := last_played.resumable(cfg.state_dir)) is None or len(place.songs) != songs:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return place


def test_queueing_without_a_player_plays(
    mix: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(mix, "--json", "player", "queue") == 0
    assert json.loads(capsys.readouterr().out)["data"] == []
    assert run(mix, "player", "queue", "clear") == 1
    assert run(mix, "-q", "play", "Mix", "--background", "--next") == 0
    assert shown(cfg) == "[One] Two Three"
    assert run(mix, "--json", "play", "Mix", "--background", "--queue") == 0
    assert '"queued": 3' in capsys.readouterr().out
    assert shown(cfg) == "[One] +One +Two +Three Two Three"
    assert run(mix, "play", "Mix", "--background", "--queue", "--start", "2") == 2


def test_a_long_list_is_shuffled_in_a_moment(mix: Path, cfg: MusicConfig) -> None:
    song = PlaylistEntry(1, "Alpha - One", str(mix / "Tracks" / "Alpha - One.mp3"))
    draw = drawer(lambda: pytest.fail("not asked"))
    control.play_in_background(cfg, "mpv", begin([song] * 5000, 4000, "off", draw))
    began = time.monotonic()
    assert set_mode(cfg, "shuffle", "on", draw).has_previous is False
    assert set_mode(cfg, "shuffle", "off", draw).has_previous is True
    assert time.monotonic() - began < 8
    listing = queue.read(cfg)
    assert listing
    place = listing.place
    assert place.position == 4000 and [s.id for s in place.songs] == [*range(1, 5001)]


@pytest.mark.parametrize(
    ("words", "source"),
    [
        (["play", "Mix", "--background"], Source("playlist", "Mix")),
        (["list mix | sort title | limit 2 | play --background"], Source("playlist", "Mix")),
        (["from Mix | play --background"], Source("playlist", "Mix")),
        (["library | play --background"], Source("library")),
        (["list Mix Other | play --background"], Source("query")),
        (['library | play --background --source "artist:Alpha Beta"'], Source("artist", "Alpha Beta")),
        (["play", "Mix", "--background", "--source", "smart:Best: of"], Source("smart", "Best: of")),
    ],
)
def test_the_status_says_what_was_played(
    mix: Path, cfg: MusicConfig, words: list[str], source: Source
) -> None:
    assert run(mix, "-q", "add", str(mix / "Tracks" / "Alpha - One.mp3"), "-p", "Other") == 0
    assert run(mix, "-q", *words) == 0
    assert status(cfg).source == source
    act(cfg, "stop")
    waiting = last(cfg)
    assert waiting and waiting.source == source
    assert run(mix, "-q", "play", "--resume", "--background") == 0
    assert run(mix, "-q", "player", "shuffle", "on") == 0
    assert status(cfg).source == source


def test_a_renamed_playlist_still_plays(mix: Path, cfg: MusicConfig) -> None:
    """The undo is from before the new name."""
    assert run(mix, "-q", "play", "Mix", "--background") == 0
    assert run(mix, "-q", "play", "Mix", "--background", "--next") == 0
    assert run(mix, "-q", "playlist", "rename", "Mix", "Gym") == 0
    assert status(cfg).source == Source("playlist", "Gym")
    assert run(mix, "-q", "player", "queue", "undo") == 0
    assert status(cfg).source == Source("playlist", "Gym")
    act(cfg, "stop")
    assert run(mix, "-q", "playlist", "rename", "Gym", "Run") == 0
    waiting = last(cfg)
    assert waiting and waiting.source == Source("playlist", "Run")


def test_the_artist_of_an_album_is_there_again_after_a_stop(mix: Path, cfg: MusicConfig) -> None:
    source = Source("album", "The LP", "Juno")
    assert run(mix, "-q", "play", "Mix", "--background", "--source", str(source)) == 0
    assert status(cfg).source == source
    act(cfg, "next")
    act(cfg, "stop")
    assert last(cfg).source == source  # type: ignore[union-attr]
    assert run(mix, "-q", "play", "--resume", "--background") == 0
    assert status(cfg).source == source
