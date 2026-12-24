"""YouTube takes the computer for a robot: lists wait and go on, and what is left is no failure. No network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.progress import no_progress
from musicctl.core.store import PlaylistStore
from musicctl.download import cookies, patience, resolve_and_download
from musicctl.download.patience import YouTubeRefusesError
from musicctl.download.spotdl import spotdl_download_args
from musicctl.download.spotdl_env import find_spotdl
from musicctl.errors import MusicctlError
from musicctl.settings import choices
from musicctl.sources.base import RemoteTrack
from musicctl.sources.spotify.download import download_tracks
from musicctl.sync.failures import FailureLog
from tests.fake_downloaders import Downloaders, video
from tests.test_regressions import cli

FOREVER = 999
SONGS = [("Juno Reed", "Harbour"), ("Mira Vale", "Tides"), ("Ada Finch", "Lanterns")]


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    fake = Downloaders(tmp_path / "bin", monkeypatch)
    videos = [video(f"v{n}", title, artist) for n, (artist, title) in enumerate(SONGS)]
    fake.set(youtube=videos, broken=("spotdl",))
    return fake


@pytest.fixture(autouse=True)
def waited(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The seconds that are waited, without waiting."""
    seconds: list[int] = []
    monkeypatch.setattr(patience, "_wait", lambda pause: seconds.append(pause) if pause else None)
    return seconds


def add_all(
    cfg: MusicConfig, rows: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> dict[str, Any]:
    file = cfg.path.parent / "songs.json"
    file.write_text(json.dumps(rows), encoding="utf-8")
    capsys.readouterr()
    cli(cfg, "--json", "batch", str(file), "--yt", "-p", "Mix", "--no-refresh")
    answer: dict[str, Any] = json.loads(capsys.readouterr().out)
    return answer


ROWS = [{"artist": artist, "title": title} for artist, title in SONGS]


def test_a_list_waits_and_goes_on(
    cfg: MusicConfig, web: Downloaders, waited: list[int], capsys: pytest.CaptureFixture[str]
) -> None:
    web.refuse(2)
    answer = add_all(cfg, ROWS, capsys)
    assert (answer["data"]["processed"], answer["data"]["left"], answer["ok"]) == (3, [], True)
    assert waited[:2] == [30, 120] and set(waited[2:]) == {patience.PAUSE}


def test_from_a_refusal_to_the_rest(
    cfg: MusicConfig, web: Downloaders, waited: list[int], capsys: pytest.CaptureFixture[str]
) -> None:
    """What is left is another batch: only these songs, into the same playlist."""
    web.refuse(FOREVER)
    answer = add_all(cfg, ROWS, capsys)
    data, calls = answer["data"], len(web.calls())
    assert (data["errors"], data["failed"], len(data["left"])) == (0, [], 3)
    assert waited == [30, 120, 300] and calls == 4, "it stops asking"
    [warning] = answer["meta"]["warnings"]
    assert warning.startswith("3 songs left. YouTube refuses") and "cookies-from" not in warning
    assert answer["meta"]["actions"] == ["edit_settings"]

    web.refuse(0)
    again = add_all(cfg, data["left"], capsys)["data"]
    assert [row["results"][0]["playlist"] for row in again["items"]] == ["Mix"] * 3
    assert again["left"] == []


def test_the_log_has_the_rest_to_do_again(
    cfg: MusicConfig, web: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    """The GUI keeps what is `left` in the same file, and runs what the log has once more."""
    log, file = ActivityLog(cfg.state_dir), cfg.path.parent / "songs.json"
    add_all(cfg, ROWS[:1], capsys)
    web.refuse(FOREVER)
    left = add_all(cfg, ROWS, capsys)["data"]["left"]
    first = log.entries()[0]
    assert (first.state, first.action) == ("failed", "edit_settings")
    file.write_text(json.dumps(left), encoding="utf-8")
    web.refuse(0)
    assert main([*first.args]) == 0
    again = log.entries()[0]
    assert (again.state, again.args) == ("done", first.args)
    songs = [entry.label for entry in PlaylistStore(cfg).load("Mix")]
    assert sorted(songs) == sorted(f"{artist} - {title}" for artist, title in SONGS), "each once"


def test_one_song_does_not_wait(cfg: MusicConfig, web: Downloaders, waited: list[int]) -> None:
    web.refuse(FOREVER)
    with pytest.raises(YouTubeRefusesError) as told:
        resolve_and_download(cfg, artist="Juno Reed", title="Harbour", searches=("youtube",))
    assert told.value.action == "edit_settings" and not waited and len(web.calls()) == 1


def test_a_song_in_the_library_needs_no_youtube(
    cfg: MusicConfig, web: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    assert len(add_all(cfg, ROWS[2:], capsys)["data"]["items"]) == 1
    web.refuse(FOREVER)
    data = add_all(cfg, ROWS, capsys)["data"]
    assert [row["row"] for row in data["items"]] == [3] and len(data["left"]) == 2


def test_spotdl_keeps_the_reason_for_itself(cfg: MusicConfig, web: Downloaders, waited: list[int]) -> None:
    """It ends with 0 and names the video. A song that was refused must not count as missing for a week."""
    web.set(swallowed=True)
    web.refuse(FOREVER)
    link = "https://open.spotify.com/track/1"
    track = RemoteTrack("sp:1", link, "Harbour", ("Juno Reed",), 200, "Mix", "u", 1)
    download_tracks(find_spotdl(), cfg, [track], cfg.path.parent, no_progress)
    assert track.trouble.later and waited == [30, 120, 300]
    web.refuse(0)
    other = RemoteTrack("sp:2", link, "Tides", ("Mira Vale",), 200, "Mix", "u", 2)
    download_tracks(find_spotdl(), cfg, [other], cfg.path.parent, no_progress)
    assert not other.trouble.later, "that is something else"


def test_a_sync_tries_them_again_the_next_time(
    cfg: MusicConfig, web: Downloaders, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    song = {
        **{"song_id": "ytm:v0", "url": "https://music.youtube.com/watch?v=v0000000000", "name": "Harbour"},
        **{
            "artists": ["Juno Reed"],
            "duration": 200,
            "list_name": "Mix",
            "list_url": "u",
            "list_position": 1,
        },
    }
    monkeypatch.setattr("musicctl.sources.ytmusic.run_json_helper", lambda *_, **__: [song])
    web.refuse(FOREVER)
    assert cli(cfg, "--json", "sync", "ytmusic", "--playlist", "PL1", "--no-refresh") == 1
    [report] = json.loads(capsys.readouterr().out)["data"]["reports"]
    assert (report["failed_downloads"], [song["later"] for song in report["not_downloaded"]]) == (0, [True])
    assert not FailureLog(cfg.state_dir).items
    web.refuse(0)
    assert cli(cfg, "sync", "ytmusic", "--playlist", "PL1", "--no-refresh") == 0


def with_login(cfg: MusicConfig, chosen: str) -> MusicConfig:
    text = cfg.path.read_text(encoding="utf-8")
    cfg.path.write_text(f"{text}\n[download]\ncookies = {json.dumps(chosen)}\n", encoding="utf-8")
    return load_config(cfg.path)


def test_the_login_is_given_to_every_program(cfg: MusicConfig, web: Downloaders) -> None:
    assert cookies.for_ytdlp(cfg) == cookies.for_spotdl(cfg) == cookies.for_mpv(cfg) == []
    chosen = with_login(cfg, "firefox")
    resolve_and_download(chosen, artist="Juno Reed", title="Harbour", searches=("youtube",))
    search, download = web.calls()
    for call in (search, download):
        assert call[call.index("--cookies-from-browser") + 1] == "firefox"
    assert "--yt-dlp-args=--cookies-from-browser firefox" in spotdl_download_args("x", chosen, cfg.path)
    assert cookies.for_mpv(chosen) == ["--ytdl-raw-options-append=cookies-from-browser=firefox"]


def test_the_login_from_a_file(cfg: MusicConfig, tmp_path: Path) -> None:
    file = tmp_path / "my cookies.txt"
    chosen = with_login(cfg, str(file))
    with pytest.raises(MusicctlError, match="not there") as told:
        cookies.for_ytdlp(chosen)
    assert told.value.action == "edit_settings"
    file.write_text("", encoding="utf-8")
    assert cookies.for_ytdlp(chosen) == ["--cookies", str(file)]


def test_windows_offers_only_what_works(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    from musicctl.platform.windows.programs import UNREADABLE_BROWSERS

    monkeypatch.setattr(cookies, "UNREADABLE_BROWSERS", UNREADABLE_BROWSERS)
    monkeypatch.setattr(choices, "UNREADABLE_BROWSERS", UNREADABLE_BROWSERS)
    assert [choice.value for choice in choices.youtube_logins(cfg) if choice.here] == ["", "firefox"]
    with pytest.raises(MusicctlError, match="Chrome cannot be used"):
        cookies.for_ytdlp(with_login(cfg, "chrome"))
