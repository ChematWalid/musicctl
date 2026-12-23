"""`add`, `batch`, `import`, daily playlists and `sync` take the song that was asked for, or none."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.store import PlaylistStore
from musicctl.download import NoSameSongError, resolve_and_download
from musicctl.download.spotdl_env import find_spotdl
from musicctl.ops.tracks import localize
from musicctl.smart.context import Candidate
from musicctl.sources.base import RemoteTrack
from musicctl.sources.spotify.download import download_tracks
from musicctl.ui.progress import ProgressTracker
from tests.fake_downloaders import Downloaders, spotify, video

LIVE = video("live", "Juno Reed - Tide (Live)")
COVER = video("cover", "Juno Reed - Tide (Cover by Mira Vale)", "Mira Vale")
RIGHT = video("right", "Juno Reed - Tide (Official Video) [4K]", "Some Label")
URL = "https://www.youtube.com/watch?v="


@pytest.fixture
def found(cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    return Downloaders(tmp_path / "programs", monkeypatch)


def files(cfg: MusicConfig) -> set[str]:
    return {path.name for path in cfg.tracks_dir.iterdir()}


def cli(cfg: MusicConfig, *args: str) -> int:
    return main(["-c", str(cfg.path), *args])


def add(cfg: MusicConfig, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, dict[str, Any]]:
    capsys.readouterr()
    code = cli(cfg, "--json", "add", *args, "-p", "Mix")
    return code, json.loads(capsys.readouterr().out)


def test_first_wrong_second_right(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    found.set(youtube=[LIVE, COVER, RIGHT], broken=("spotdl",))
    code, envelope = add(cfg, capsys, "Juno Reed - Tide")
    assert code == 0 and Path(envelope["data"]["track"]).name == "Juno Reed - Tide.mp3"
    assert found.downloaded() == [URL + RIGHT["id"]]


def test_only_other_versions(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    before = files(cfg)
    found.set(youtube=[video("other", "Juno Reed - Harbour"), LIVE, COVER])
    code, envelope = add(cfg, capsys, "Juno Reed - Tide", "--yt")
    assert code == 1 and files(cfg) == before and not found.downloaded()
    assert "Juno Reed - Tide" in envelope["error"]["message"]
    assert envelope["data"]["track"] is None
    choices = envelope["data"]["choices"]
    assert choices[0] == {
        "title": LIVE["title"],
        "channel": "somebody",
        "seconds": 200,
        "url": URL + LIVE["id"],
        "why": "it is \u201clive\u201d",
    }
    assert [c["why"] for c in choices] == [
        "it is \u201clive\u201d",
        "it is \u201ccover\u201d",
        "another title",
    ]
    assert cli(cfg, "add", "Juno Reed - Tide", "--yt", "-p", "Mix") == 1
    out = capsys.readouterr().out
    assert "by its link" in out and URL + LIVE["id"] in out


def test_a_link_is_taken_as_it_is(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    found.set(youtube=[LIVE])
    code, _ = add(cfg, capsys, URL + LIVE["id"], "--artist", "Juno Reed", "--title", "Tide")
    assert code == 0 and found.downloaded() == [URL + LIVE["id"]]


def test_nothing_found(cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]) -> None:
    code, envelope = add(cfg, capsys, "Juno Reed - Tide", "--yt")
    assert code == 1 and envelope["data"]["choices"] == []


def test_a_failing_search_is_no_empty_one(cfg: MusicConfig, found: Downloaders) -> None:
    found.set(broken=("yt-dlp",))
    with pytest.raises(RuntimeError, match="no network"):
        resolve_and_download(cfg, "Juno Reed - Tide", searches=("youtube",))


def test_spotdl_right(cfg: MusicConfig, found: Downloaders) -> None:
    found.set(youtube=[RIGHT], spotdl=[spotify("Tide - 2011 Remaster")])
    assert resolve_and_download(cfg, "Juno Reed - Tide").path.name == "Juno Reed - Tide - 2011 Remaster.mp3"
    assert not found.downloaded()


@pytest.mark.parametrize(
    "other",
    [
        spotify("Tide (Live)"),
        spotify("High Tide"),
        spotify("Tide", artist="Mira Vale"),
        spotify("Tide", album="Live at the Sea"),
    ],
)
def test_spotdl_found_another_song(cfg: MusicConfig, found: Downloaders, other: dict[str, Any]) -> None:
    before = files(cfg)
    found.set(youtube=[LIVE, RIGHT], spotdl=[other])
    track = resolve_and_download(cfg, "Juno Reed - Tide")
    assert files(cfg) == before | {"Juno Reed - Tide.mp3"} == before | {track.path.name}
    assert found.downloaded() == [URL + RIGHT["id"]]


def test_another_song_that_was_there_before_stays(cfg: MusicConfig, found: Downloaders) -> None:
    found.set(spotdl=[spotify("High Tide")], youtube=[LIVE])
    mine = resolve_and_download(cfg, "Juno Reed - High Tide").path
    before = files(cfg)
    with pytest.raises(NoSameSongError):
        resolve_and_download(cfg, "Juno Reed - Tide")
    assert files(cfg) == before >= {mine.name, "Juno Reed - High Tide.lrc"}


def test_what_spotdl_found_is_a_choice(cfg: MusicConfig, found: Downloaders) -> None:
    found.set(spotdl=[spotify("Tide (Live)")])
    for searches in (("spotdl",), ("spotdl", "youtube")):
        with pytest.raises(NoSameSongError) as error:
            resolve_and_download(cfg, "Juno Reed - Tide", searches=searches)
        assert [(c.url, c.channel) for c in error.value.choices] == [(URL + "spotdlvideo", "Juno Reed")]


def test_known_length_and_a_mix_of_an_hour(cfg: MusicConfig, found: Downloaders) -> None:
    hour, intro = (
        video("hour", "Juno Reed - Tide", seconds=3600),
        video("intro", "Juno Reed - Tide", seconds=222),
    )
    found.set(youtube=[hour, intro, RIGHT])
    resolve_and_download(cfg, "", "Juno Reed", "Tide", searches=("youtube",), seconds=200)
    assert found.downloaded() == [URL + RIGHT["id"]]  # the nearest length first
    (cfg.tracks_dir / "Juno Reed - Tide.mp3").unlink()
    found.set(youtube=[hour, intro])
    resolve_and_download(cfg, "", "Juno Reed", "Tide", searches=("youtube",), seconds=200)
    assert found.downloaded()[1:] == [URL + intro["id"]]  # a video may begin with a scene
    (cfg.tracks_dir / "Juno Reed - Tide.mp3").unlink()
    found.set(youtube=[hour])
    for seconds in (0, 200):
        with pytest.raises(NoSameSongError):
            resolve_and_download(cfg, "", "Juno Reed", "Tide", searches=("youtube",), seconds=seconds)


def test_a_playlist_that_does_not_know_the_length(
    cfg: MusicConfig, found: Downloaders, tmp_path: Path
) -> None:
    playlist = tmp_path / "Party.m3u8"
    playlist.write_text("#EXTM3U\n#EXTINF:-1,Juno Reed - Tide\nJuno Reed - Tide.mp3\n", encoding="utf-8")
    found.set(youtube=[LIVE, RIGHT])
    assert cli(cfg, "import", str(playlist), "--yt") == 0
    assert found.downloaded() == [URL + RIGHT["id"]]


def test_batch_says_why(
    cfg: MusicConfig, found: Downloaders, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = tmp_path / "songs.csv"
    rows.write_text("artist,title\nJuno Reed,Tide\n", encoding="utf-8")
    found.set(youtube=[LIVE])
    assert cli(cfg, "--json", "batch", str(rows), "-p", "Mix", "--yt") == 1
    [failed] = json.loads(capsys.readouterr().out)["data"]["failed"]
    assert failed["row"] == 1 and failed["song"] == "Juno Reed - Tide" and "live" in failed["why"]
    assert [choice["url"] for choice in failed["choices"]] == [URL + LIVE["id"]]


def test_suggestions_and_daily_playlists_compare_the_length(
    cfg: MusicConfig, found: Downloaders, caplog: pytest.LogCaptureFixture
) -> None:
    song = Candidate(
        filename="", artist="Juno Reed", title="Tide", duration=100, label="Juno Reed - Tide", added=0.0
    )
    found.set(youtube=[RIGHT], spotdl=[spotify("Tide", seconds=200)])
    entries, failed = localize(PlaylistStore(cfg), [song], False, ProgressTracker(1, enabled=False))
    assert (entries, failed) == ([], 1) and "100 seconds longer" in caplog.text


def remote(title: str, seconds: int) -> RemoteTrack:
    return RemoteTrack(
        title, f"https://open.spotify.com/track/{title}", title, ("Juno Reed",), seconds, "Mix", "", 1
    )


def test_sync_does_not_keep_an_hour_of_a_song(
    cfg: MusicConfig, found: Downloaders, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    before = files(cfg)
    found.set(spotdl=[spotify("Tide", seconds=1200), spotify("Harbour", seconds=210)])
    songs = [remote("Tide", 200), remote("Harbour", 200)]
    kept = download_tracks(find_spotdl(), cfg, songs, tmp_path)
    assert [path.name for path in kept] == ["Juno Reed - Harbour.mp3"]
    assert files(cfg) - before == {"Juno Reed - Harbour.mp3", "Juno Reed - Harbour.lrc"}
    assert "Juno Reed - Tide" in caplog.text and "longer" in caplog.text
