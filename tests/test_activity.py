"""The activity log: what is recorded, from where, without secrets, by several processes."""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest

from musicctl import events, recording
from musicctl.cli import build_parser, main
from musicctl.commands import COMMANDS, CommandSpec, Context, player
from musicctl.core import activity
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig
from musicctl.errors import MusicctlError, NothingYetError
from musicctl.platform import programs
from musicctl.query import playing
from musicctl.server import RpcServer, Service
from musicctl.services import ytmusic
from musicctl.services.control import Status
from musicctl.sources import SOURCES
from musicctl.sources.base import RemoteTrack
from musicctl.sources.spotify import auth as spotify
from musicctl.ui.plural import count
from tests.conftest import executable, private, wait_for
from tests.test_serve import call, post
from tests.test_serve_jobs import Listener, command, rpc  # noqa: F401
from tests.test_sync_engine import FakeSource, remote

SECRET = "AQDsecretsecret"


def musicctl(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def log_of(cfg: MusicConfig) -> list[dict[str, Any]]:
    return [asdict(e) for e in ActivityLog(cfg.state_dir).entries()]


def test_a_change_is_recorded_with_its_result(
    sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert musicctl(sandbox, "playlist", "create", "Mix") == 0
    assert musicctl(sandbox, "playlist", "create", "Mix") != 0
    failed, done = log_of(cfg)
    assert done["command"] == f"-c {sandbox / 'config.toml'} playlist create Mix"
    assert (done["title"], done["state"], done["origin"]) == ("Created the playlist Mix", "done", "terminal")
    assert "Mix" in done["summary"] and done["error"] is None and 0 <= done["seconds"] < 60
    assert activity.datetime.fromisoformat(done["at"]).tzinfo is not None
    assert failed["state"] == "failed" and "exists" in failed["error"]
    path = cfg.state_dir / "activity.jsonl"
    assert private(path)
    capsys.readouterr()
    assert musicctl(sandbox, "activity", "--limit", "1", "--json") == 0
    assert json.loads(capsys.readouterr().out)["data"] == [failed]
    assert musicctl(sandbox, "activity", "--limit", "0") == 2


def test_what_helps_is_recorded_with_the_error(
    sandbox: Path, cfg: MusicConfig, request: pytest.FixtureRequest
) -> None:
    add: Callable[..., None] = request.getfixturevalue("command")

    def raises(ctx: Context) -> int:
        raise MusicctlError("No login.", action="login_lastfm")

    def warns(ctx: Context) -> int:
        logging.getLogger("musicctl").warning("Nothing came.", extra={"action": "login_spotify"})
        return 1

    for name, run in (("raises", raises), ("warns", warns)):
        add(name, run, mutates=True)
        assert musicctl(sandbox, name) == 1
    assert [(it["error"], it["action"]) for it in log_of(cfg)] == [
        ("Nothing came.", "login_spotify"),
        ("No login.", "login_lastfm"),
    ]


READS = [
    ["list"], ["list", "Mix"], ["show", "Alpha"], ["search", "x"], ["stats"], ["auth", "status"], ["smart"],
    ["smart", "starters"], ["player"], ["players"], ["cover", "Alpha - One.mp3"], ["activity"], ["config", "show"],
    ["doctor"], ["query", "list Mix"], ["query", "--explain", "list Mix | add New"], ["export", "Mix", "-o", "-"],
    ["duplicates"], ["undo", "Mix", "--list"], ["playlist", "delete", "Mix", "--dry-run"], ["plugins"],
]  # fmt: skip


def test_reads_and_dry_runs_are_not_recorded(sandbox: Path, cfg: MusicConfig) -> None:
    musicctl(sandbox, "playlist", "create", "Mix")
    for args in READS:
        musicctl(sandbox, *args)
    assert [e["title"] for e in log_of(cfg)] == ["Created the playlist Mix"]


def test_every_command_that_mutates_has_a_title() -> None:
    assert [n for n, s in COMMANDS.items() if s.mutates and s.title is None] == []


def test_programs_are_recorded_by_what_they_change(sandbox: Path, cfg: MusicConfig) -> None:
    assert musicctl(sandbox, "playlist create Mix ; list | limit 2 | add Mix ; list Mix") == 0
    assert musicctl(sandbox, "list | nonsense") == 2
    assert [e["title"] for e in log_of(cfg)] == ["Created the playlist Mix; Added songs to Mix"]


def test_playback_is_recorded_only_when_it_fails(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    musicctl(sandbox, "add", str(sandbox / "Tracks" / "Alpha - One.mp3"), "-p", "Mix")
    before = log_of(cfg)
    monkeypatch.setattr(playing, "play_in_background", lambda *args: None)
    monkeypatch.setattr(player, "act", lambda *args: Status("mpv", "playing"))
    bindir = sandbox / "bin"
    bindir.mkdir()
    (bindir / "mpv").write_text("")
    executable(bindir / "mpv")
    monkeypatch.setenv("PATH", str(bindir))
    runs = [["play", "Mix", "--background"], ["list Mix | play --background"], ["player", "next"]]
    for args in runs:
        assert musicctl(sandbox, *args) == 0
    assert log_of(cfg) == before

    def fail(*args: object) -> None:
        raise MusicctlError("mpv did not start playing: Could not open audio device")

    monkeypatch.setattr(playing, "play_in_background", fail)
    monkeypatch.setattr(player, "act", fail)
    for args in runs:
        assert musicctl(sandbox, *args) == 1
    found = log_of(cfg)[: -len(before)][::-1]
    assert [e["title"] for e in found] == ["Play Mix", "Play songs", "Go to the next song"]
    assert {(e["kind"], e["state"]) for e in found} == {("playback", "failed")}
    assert musicctl(sandbox, "list Mix | add Other | play --background") == 1
    assert log_of(cfg)[0]["kind"] == "task"


def test_a_sync_says_what_it_brought(cfg: MusicConfig) -> None:
    assert recording.done("Sync Spotify", "12 new songs") == "Synced Spotify: 12 new songs"
    assert recording.done("Rename Gym to Workout", "") == "Renamed Gym to Workout"
    assert (
        recording.done("Sync Spotify; Add songs to Mix", "1 new song") == "Synced Spotify; Added songs to Mix"
    )
    assert [count(n, "song") for n in (0, 1, 2)] == ["0 songs", "1 song", "2 songs"]


class OneGone(FakeSource):
    """Downloads every song but those called `Gone...`."""

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: Any = None
    ) -> list[Path]:
        return super().download(cfg, [t for t in tracks if not t.title.startswith("Gone")], workdir, progress)


@pytest.mark.parametrize(
    ("titles", "line", "state", "missing"),
    [
        (["New", "Gone"], ["sync", "spotify"], "done", 1),
        (["New"], ["sync", "spotify"], "done", 0),
        ([], ["sync", "spotify"], "failed", 0),
        (["Gone"], ["sync", "spotify"], "done", 1),
        (["Gone", "Gone 2"], ["sync", "spotify"], "failed", 2),
        (["Gone", "Gone 2"], ["sync spotify ; playlist create Other"], "failed", 2),
        (["New", "Gone"], ["playlist create Other ; sync spotify"], "done", 1),
        (["New", "Gone"], ["sync spotify ; playlist create Other"], "failed", 1),
    ],
)
def test_a_sync_that_only_misses_songs_is_done(
    sandbox: Path,
    cfg: MusicConfig,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    titles: list[str],
    line: list[str],
    state: str,
    missing: int,
) -> None:
    songs = [remote(title, "Nobody", "Mix", number) for number, title in enumerate(titles)]
    monkeypatch.setitem(SOURCES._items, "spotify", OneGone(songs))
    code = musicctl(sandbox, *line)
    [entry] = log_of(cfg)
    assert (code, entry["state"], entry["missing"]) == (int(state == "failed" or missing > 0), state, missing)
    assert bool(entry["error"]) is (state == "failed")
    capsys.readouterr()
    assert musicctl(sandbox, "activity") == 0
    assert (" missing)" in capsys.readouterr().out) is bool(missing)


def test_a_song_that_is_still_missing_is_counted_each_time(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(SOURCES._items, "spotify", OneGone([remote("Gone", "Nobody", "Mix", 1)]))
    assert [musicctl(sandbox, "sync", "spotify") for _ in range(4)] == [1, 0, 0, 0]
    assert [(e["state"], e["missing"]) for e in log_of(cfg)] == [("done", 1)] * 4


def test_songs_that_were_not_tried_again_do_not_count_as_tried(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three tries for each of three songs, then a week without one. The exit code only tells of new failures."""
    songs = [remote(f"Gone {number}", "Nobody", "Mix", number) for number in range(3)]
    monkeypatch.setitem(SOURCES._items, "spotify", OneGone(songs))
    assert [musicctl(sandbox, "sync", "spotify") for _ in range(4)] == [1, 0, 0, 0]
    found = log_of(cfg)[::-1]
    assert [(e["state"], e["missing"]) for e in found] == [("failed", 3)] * 3 + [("done", 3)]
    assert "None of the 3 songs" in found[1]["error"]
    assert [e["action"] for e in found] == ["update_programs"] * 3 + [""]


def test_logs_of_older_versions(cfg: MusicConfig) -> None:
    row = {"at": "2026-01-02T03:04:05+00:00", "origin": "gui", "command": "x", "seconds": 1, "summary": None}
    old = [
        ("Play tracks", "done", None),
        ("Next track", "failed", "mpv has no next track."),
        ("Play Mix", "failed", "mpv is not installed."),
        ("Create the playlist Play", "done", None),
    ]
    lines = [
        json.dumps(row | {"id": str(i), "title": title, "state": state, "error": error, "process": ""})
        for i, (title, state, error) in enumerate(old)
    ]
    cfg.state_dir.mkdir(exist_ok=True)
    (cfg.state_dir / "activity.jsonl").write_text("\n".join(lines) + "\n")
    assert {e["missing"] for e in log_of(cfg)} == {0}
    kinds = [(e["title"], e["kind"]) for e in log_of(cfg)]
    assert kinds == [("Create the playlist Play", "change"), ("Play Mix", "playback")]


def test_no_text_has_a_plural_in_brackets() -> None:
    assert "(s)" not in build_parser().format_help()
    for name, spec in COMMANDS.items():
        parser = argparse.ArgumentParser()
        spec.configure(parser)
        assert "(s)" not in parser.format_help(), name


@pytest.mark.parametrize(
    "args",
    [
        ["auth", "spotify", "--finish", f"http://127.0.0.1:9900/?code={SECRET}&state=x"],
        ["auth", "spotify", f"--fin=http://127.0.0.1:9900/?code={SECRET}"],
        ["auth", "ytmusic", "--finish", f"cookie: SAPISID={SECRET}; other\nauthorization: {SECRET}"],
        ["auth", "ytmusic", "--finish"],
        [f"auth spotify --finish 'http://127.0.0.1:9900/?code={SECRET}'"],
        ["query", "--", f"list ; auth ytmusic --finish \"a '{SECRET}'\""],
        ["config", "set", "lastfm.api_secret", SECRET],
        ["config", "set", f"lastfm.api_secret={SECRET}", "x"],
        ["config", "set", "download.ytdlp_args", f'["--password={SECRET}"]'],
        ["add", f"https://me:{SECRET}@example.org/a.mp3?token={SECRET}", "-p", "Mix"],
    ],
)
def test_secrets_are_never_recorded(
    sandbox: Path, cfg: MusicConfig, args: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(cfg: MusicConfig, text: str) -> None:
        raise MusicctlError(f"Bad login {text!r}, at {text[-20:]}")

    monkeypatch.setattr(spotify, "finish_auth", refuse)
    monkeypatch.setattr(ytmusic, "finish_auth", refuse)
    monkeypatch.setattr("sys.stdin", io.StringIO(f"cookie: {SECRET}"))
    assert musicctl(sandbox, *args) != 0
    text = (cfg.state_dir / "activity.jsonl").read_text()
    assert len(log_of(cfg)) == 1
    assert "secretsecret" not in text and "***" in text
    if SECRET in "".join(args):
        assert not log_of(cfg)[0]["args"], "without the secret it would do something else"


ODD_WORDS = ["playlist", "create", "--", 'It\'s a "mix" %PATH% C:\\new مرحبا']


@pytest.mark.parametrize("system", ["posix", "windows"])
def test_a_job_knows_its_entry_whatever_a_command_line_looks_like(
    rpc: RpcServer,  # noqa: F811
    cfg: MusicConfig,
    monkeypatch: pytest.MonkeyPatch,
    system: str,
) -> None:
    """The client gets the id with the job, and the entry has the arguments as they were."""
    monkeypatch.setattr(
        programs, "command_line", import_module(f"musicctl.platform.{system}.programs").command_line
    )
    listener = Listener(rpc)
    started = call(rpc, "start", args=ODD_WORDS, title="Make “It's a mix”")
    listener.finished(started["job"])
    [entry] = log_of(cfg)
    assert entry["id"] == started["entry"]
    assert entry["args"] == ODD_WORDS
    assert entry["title"] == "Made “It's a mix”"


def test_a_job_without_a_title_has_that_of_its_command(rpc: RpcServer, cfg: MusicConfig) -> None:  # noqa: F811
    listener = Listener(rpc)
    listener.finished(call(rpc, "start", args=["playlist", "create", "Mix"])["job"])
    assert [entry["title"] for entry in log_of(cfg)] == ["Created the playlist Mix"]


def test_what_only_reads_is_not_recorded_whatever_its_title(rpc: RpcServer, cfg: MusicConfig) -> None:  # noqa: F811
    listener = Listener(rpc)
    listener.finished(call(rpc, "start", args=["list"], title="Look")["job"])
    assert log_of(cfg) == []


def test_arguments_are_left_out_when_they_are_very_long(sandbox: Path, cfg: MusicConfig) -> None:
    """Half a command does something else."""
    assert musicctl(sandbox, "playlist", "delete", *["x" * 100] * 50) != 0
    [entry] = log_of(cfg)
    assert entry["args"] == () or entry["args"] == []


def test_a_start_without_anything_is_no_failure(
    command: Any,  # noqa: F811
    sandbox: Path,
    cfg: MusicConfig,
) -> None:
    def run(ctx: Context) -> int:
        raise NothingYetError("There is nothing to start from yet.", action="add_songs")

    command("begin", run, mutates=True)
    assert musicctl(sandbox, "begin") == 1
    [entry] = log_of(cfg)
    assert (entry["state"], entry["error"]) == ("done", None)
    assert (entry["summary"], entry["action"]) == ("There is nothing to start from yet.", "add_songs")


def test_the_login_address_is_not_recorded(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"https://accounts.example.org/authorize?client_id=1&state={SECRET}&token={SECRET}"
    monkeypatch.setattr(spotify, "start_auth", lambda cfg: url)
    assert musicctl(sandbox, "auth", "spotify", "--start") == 0
    [entry] = log_of(cfg)
    assert entry["title"] == "Began to log in to Spotify" and SECRET not in json.dumps(entry)


def test_origin_is_who_asked(
    rpc: RpcServer,  # noqa: F811
    cfg: MusicConfig,
    sandbox: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    On Windows, `test_windows_timers.py` has it. A terminal that systemd started has `SYSTEMD_EXEC_PID`
    too.
    """
    body = {"jsonrpc": "2.0", "id": 1, "method": "command", "params": {"args": ["playlist", "create", "A"]}}
    post(rpc, body, {"X-Musicctl-Client": "gui"})
    body["params"] = {"args": ["playlist", "create", "B"]}
    post(rpc, body)
    listener = Listener(rpc)
    start = body | {"method": "start", "params": {"args": ["playlist", "create", "C"]}}
    post(rpc, start, {"X-Musicctl-Client": "gui"})
    listener.until(lambda e: e["type"] == "finished")
    if sys.platform != "win32":
        monkeypatch.setenv("SYSTEMD_EXEC_PID", str(os.getpid()))
        musicctl(sandbox, "playlist", "create", "D")
        assert log_of(cfg)[0]["origin"] == "timer"
    monkeypatch.setenv("SYSTEMD_EXEC_PID", "1")
    musicctl(sandbox, "playlist", "create", "E")
    found = {e["title"][-1]: e["origin"] for e in log_of(cfg) if e["origin"] != "timer"}
    assert found == {"A": "gui", "B": "serve", "C": "gui", "E": "terminal"}


def test_events_tell_about_every_process(
    rpc: RpcServer,  # noqa: F811
    sandbox: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(events, "EVENT_SOURCES", [events.activity_changes])
    musicctl(sandbox, "playlist", "create", "Before")
    listener = Listener(rpc)
    cmd = [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "playlist", "create", "Mix"]
    subprocess.run(cmd, check=True, capture_output=True)
    seen = listener.until(lambda e: e["type"] == "activity" and e["entry"]["state"] == "done")
    assert {e["entry"]["title"] for e in seen} <= {"Create the playlist Mix", "Created the playlist Mix"}


@pytest.mark.parametrize("kind", ["interrupt", "crash", "partial"])
def test_how_a_run_ends(
    command: Any,  # noqa: F811
    sandbox: Path,
    cfg: MusicConfig,
    kind: str,
) -> None:
    def run(ctx: Context) -> int:
        if kind == "interrupt":
            raise KeyboardInterrupt
        if kind == "crash":
            raise RuntimeError("broken")
        recording.log.warning("One failed.")
        ctx.out.emit({}, "a: 1\n  detail\nb: 2")
        return 1

    COMMANDS.register("probe", CommandSpec("probe", "Probe it", lambda p: None, run))
    if kind == "crash":
        with pytest.raises(RuntimeError):
            musicctl(sandbox, "probe")
    else:
        musicctl(sandbox, "probe")
    [e] = log_of(cfg)
    assert e["title"] == "Probe it"
    expected = {
        "interrupt": ("cancelled", None, None),
        "crash": ("failed", "broken", None),
        "partial": ("failed", "One failed.", "a: 1; b: 2"),
    }
    assert (e["state"], e["error"], e["summary"]) == expected[kind]


def test_a_killed_process_does_not_run_forever(cfg: MusicConfig) -> None:
    code = (
        "import sys, time, pathlib; from musicctl.core.activity import ActivityLog;"
        "ActivityLog(pathlib.Path(sys.argv[1])).start('terminal', 'play', 'Play'); print('x', flush=True);"
        "time.sleep(60)"
    )
    cmd = [sys.executable, "-c", code, str(cfg.state_dir)]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        assert proc.stdout is not None
        proc.stdout.readline()
        time.sleep(0.05)
        [running] = log_of(cfg)
        assert running["state"] == "running" and running["seconds"] > 0
        proc.kill()
    [ended] = wait_for(lambda: [e for e in log_of(cfg) if e["state"] != "running"])
    assert ended["state"] == "failed" and "ended before" in ended["error"]


def test_many_processes_write_one_bounded_file(cfg: MusicConfig) -> None:
    code = (
        "import sys, pathlib; from musicctl.core import activity as a; a.MAX_BYTES = 120000; a.KEPT_BYTES = 80000\n"
        "log = a.ActivityLog(pathlib.Path(sys.argv[1]))\n"
        "for i in range(150):\n"
        "    entry = log.start('terminal', sys.argv[2], str(i)); log.finish(entry, 'done', 0, None, None)\n"
        "    assert any(e.id == entry.id and e.state == 'done' for e in log.entries()), 'lost'"
    )
    running = [subprocess.Popen([sys.executable, "-c", code, str(cfg.state_dir), str(n)]) for n in range(5)]
    assert [p.wait(60) for p in running] == [0] * 5
    path = cfg.state_dir / "activity.jsonl"
    assert 40000 < path.stat().st_size < 121000 and private(path)
    for line in path.read_text().splitlines():
        json.loads(line)
    last = {e["command"]: e for e in reversed(log_of(cfg))}
    assert all(e["state"] == "done" for e in last.values())
    assert log_of(cfg)[0]["title"] == "149"


def test_a_long_run_stays_while_newer_ones_are_dropped(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(activity, "MAX_BYTES", 6000)
    monkeypatch.setattr(activity, "KEPT_BYTES", 3000)
    journal = activity.ActivityLog(cfg.state_dir)
    journal.start("timer", "sync", "Sync")
    for i in range(60):
        journal.finish(journal.start("terminal", "play", str(i)), "done", 0, None, None)
    found = journal.entries()
    assert len(found) < 30 and found[0].title == "59"
    assert (found[-1].title, found[-1].state) == ("Sync", "running")


def test_damage_and_an_unwritable_log_do_not_stop_commands(
    sandbox: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    """A name that no file can have is recorded all the same."""
    path = cfg.state_dir / "activity.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b'[1]\n{"id": "half\xff')
    assert musicctl(sandbox, "playlist", "create", "Mix\udcff") == 2
    assert len(log_of(cfg)) == 1
    assert musicctl(sandbox, "activity", "--json") == 0
    path.unlink()
    path.mkdir()
    capsys.readouterr()
    assert musicctl(sandbox, "playlist", "create", "Other", "--json") == 0
    assert "not recorded" in json.loads(capsys.readouterr().out)["meta"]["warnings"][0]


def test_the_log_is_not_in_backups(sandbox: Path, cfg: MusicConfig) -> None:
    from musicctl.backup.layout import is_state

    assert not is_state("activity.jsonl")
    assert Service(sandbox / "config.toml").command(["activity"])["data"] == []


def test_a_pasted_text_hides_its_secrets_and_no_plain_words() -> None:
    pasted = f"POST /browse request headers cookie: SAPISID={SECRET}; other=1\n" + "accept: text\n" * 20
    said = f"Copy the request headers of a request named \u201cbrowse\u201d, not {SECRET}."
    assert recording._without(said, [pasted]) == said.replace(f"{SECRET}.", "***")
