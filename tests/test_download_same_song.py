"""`add`, `batch`, `import`, daily playlists and `sync` take the song that was asked for, or none."""

from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig
from musicctl.core.progress import StepProgress, no_progress
from musicctl.core.store import PlaylistStore
from musicctl.download import NoSameSongError, resolve_and_download
from musicctl.download.spotdl_env import find_spotdl
from musicctl.errors import DownloadError
from musicctl.ops.tracks import localize
from musicctl.platform.programs import command_line
from musicctl.services import suggestions
from musicctl.smart.context import Candidate
from musicctl.sources.base import SOURCES, FetchRequest, RemoteTrack, Trouble
from musicctl.sources.spotify.download import download_tracks
from musicctl.sync.engine import SyncEngine, SyncOptions
from musicctl.sync.failures import FailureLog
from musicctl.ui.progress import ProgressTracker
from tests.fake_downloaders import Downloaders, spotify, video

LIVE = video("live", "Juno Reed - Tide (Live)")
COVER = video("cover", "Juno Reed - Tide (Cover by Mira Vale)", "Mira Vale")
RIGHT = video("right", "Juno Reed - Tide (Official Video) [4K]", "Some Label")
PICTURE = b"\xff\xd8\xff" + bytes(20)
BAHR = "\u0628\u062d\u0631"
URL = "https://www.youtube.com/watch?v="


@pytest.fixture
def found(cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    monkeypatch.setattr(suggestions, "_download", lambda address: PICTURE if "live" in address else None)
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
        "cover": str(cfg.state_dir / "choices" / f"{LIVE['id']}.jpg"),
    }
    assert Path(choices[0]["cover"]).read_bytes() == PICTURE and choices[1]["cover"] is None
    assert [c["why"] for c in choices] == [
        "it is \u201clive\u201d",
        "it is \u201ccover\u201d",
        "another title",
    ]
    assert cli(cfg, "add", "Juno Reed - Tide", "--yt", "-p", "Mix") == 1
    out = capsys.readouterr().out
    assert "by its link" in out and URL + LIVE["id"] in out


def test_words_without_a_line_between_artist_and_title_are_one_search(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    """spotDL took more than a minute before there was anything to choose from."""
    found.set(youtube=[video("one", "Bahr", "Mira Vale"), LIVE], spotdl=[spotify("Tide")])
    code, envelope = add(cfg, capsys, "Mira wgz")
    assert code == 1 and [call[0] for call in found.calls()] == ["yt-dlp"]
    choices = envelope["data"]["choices"]
    assert [(c["title"], c["why"]) for c in choices] == [
        ("Bahr", ""),
        (LIVE["title"], "it is \u201clive\u201d"),
    ]
    assert envelope["error"]["message"] == "No result is surely \u201cMira wgz\u201d. Choose one."
    add(cfg, capsys, "Mira wgz", "--no-fallback-yt")
    assert found.calls()[-1][0] == "spotdl", "somebody who wants it gets it"


def test_a_song_named_without_a_line_is_still_added_alone(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    found.set(youtube=[LIVE, RIGHT])
    assert add(cfg, capsys, "tide juno reed")[0] == 0
    assert found.downloaded() == [URL + RIGHT["id"]]


def test_a_refused_song_is_a_row_as_everywhere_and_the_log_counts_it(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    found.set(youtube=[LIVE])
    _, envelope = add(cfg, capsys, "Juno Reed - Tide", "--yt")
    [row] = envelope["data"]["not_downloaded"]
    assert (row["song"], row["playlist"], row["choices"]) == (
        "Juno Reed - Tide",
        "Mix",
        envelope["data"]["choices"],
    )
    assert (row["artist"], row["title"]) == ("Juno Reed", "Tide")
    [entry] = ActivityLog(cfg.state_dir).entries()
    assert (entry.state, entry.missing, entry.summary) == ("failed", 1, "Nothing was downloaded.")


def test_without_a_network_it_says_so(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    offline = "ERROR: [youtube:search] Unable to download API page: Failed to resolve 'www.youtube.com'"
    found.set(broken=("yt-dlp",), why=offline)
    code, envelope = add(cfg, capsys, "Mira wgz")
    assert (code, envelope["error"]["message"]) == (1, "YouTube does not answer. Is there a network?")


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
    with pytest.raises(DownloadError, match="no network"):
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
    """The nearest length comes first. A video may begin with a scene."""
    hour, intro = (
        video("hour", "Juno Reed - Tide", seconds=3600),
        video("intro", "Juno Reed - Tide", seconds=222),
    )
    found.set(youtube=[hour, intro, RIGHT])
    resolve_and_download(cfg, "", "Juno Reed", "Tide", searches=("youtube",), seconds=200)
    assert found.downloaded() == [URL + RIGHT["id"]]
    (cfg.tracks_dir / "Juno Reed - Tide.mp3").unlink()
    found.set(youtube=[hour, intro])
    resolve_and_download(cfg, "", "Juno Reed", "Tide", searches=("youtube",), seconds=200)
    assert found.downloaded()[1:] == [URL + intro["id"]]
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
    entries, [refused] = localize(
        PlaylistStore(cfg), [song], False, ProgressTracker(1, enabled=False), nullcontext, playlist="Mix"
    )
    assert not entries and "100 seconds longer" in caplog.text and "musicctl add" not in caplog.text
    assert (refused["song"], refused["playlist"]) == ("Juno Reed - Tide", "Mix") and refused["choices"]


def test_a_song_with_a_link_is_not_searched_for(cfg: MusicConfig, found: Downloaders) -> None:
    song = Candidate(
        "", "Juno Reed, Mira Vale - Tide", "Juno Reed, Mira Vale", "Tide", 0, 0, url=URL + LIVE["id"]
    )
    found.set(youtube=[RIGHT, LIVE], spotdl=[spotify("Tide", seconds=200)])
    [entry], refused = localize(
        PlaylistStore(cfg), [song], False, ProgressTracker(1, enabled=False), nullcontext
    )
    assert found.downloaded() == [URL + LIVE["id"]] and not refused
    assert entry.filename == "Juno Reed - Tide.mp3"


def test_the_second_search_is_no_problem(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    found.set(youtube=[RIGHT], spotdl=[])
    assert cli(cfg, "--json", "add", "Juno Reed - Tide", "-p", "Mix") == 0
    assert json.loads(capsys.readouterr().out)["meta"]["warnings"] == []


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
    trouble = songs[0].trouble
    assert "seconds longer" in trouble.why and trouble.url == URL + "spotdlvideo" and not caplog.text


def test_the_next_video_when_one_is_gone(cfg: MusicConfig, found: Downloaders) -> None:
    videos = [video(f"n{i}", "Juno Reed - Tide") | {"gone": True} for i in range(4)]
    found.set(youtube=[videos[0], LIVE, videos[1], RIGHT])
    resolve_and_download(cfg, "Juno Reed - Tide", searches=("youtube",))
    assert found.downloaded() == [URL + v["id"] for v in (videos[0], videos[1], RIGHT)]
    (cfg.tracks_dir / "Juno Reed - Tide.mp3").unlink()
    found.set(youtube=videos)
    before = files(cfg)
    with pytest.raises(DownloadError, match="Video unavailable") as error:
        resolve_and_download(cfg, "Juno Reed - Tide", searches=("youtube",))
    assert len(found.downloaded()) == 3 + 3 and files(cfg) == before
    assert videos[2]["id"] in str(error.value) and videos[3]["id"] not in str(error.value)


def test_a_title_in_other_letters(
    cfg: MusicConfig, found: Downloaders, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its length is not known."""
    other = video("arabic", BAHR, "Mira Vale - Topic")
    names = video("names", BAHR, "\u0645\u064a\u0631\u0627 - Topic")
    live = video("live", "Mira Vale - Bahr (Live)")
    found.set(youtube=[video("harbour", "Mira Vale - Harbour"), live, names, other])
    code, envelope = add(cfg, capsys, "Mira Vale - Bahr", "--yt")
    assert code == 1 and envelope["data"]["choices"][0]["url"] == URL + other["id"]
    assert [choice["why"] for choice in envelope["data"]["choices"]] == [
        "its title is in other letters",
        "its names are in other letters",
        "it is \u201clive\u201d",
        "another title",
    ]
    resolve_and_download(cfg, "", "Mira Vale", "Bahr", searches=("youtube",), seconds=203)
    assert found.downloaded() == [URL + other["id"]] and "Mira Vale - Bahr.mp3" in files(cfg)


@pytest.mark.parametrize(("seconds", "kept"), [(203, True), (0, False), (220, False)])
def test_spotdl_found_a_title_in_other_letters(
    cfg: MusicConfig, found: Downloaders, seconds: int, kept: bool
) -> None:
    found.set(spotdl=[spotify(BAHR, artist="Mira Vale")])
    if kept:
        resolve_and_download(cfg, "", "Mira Vale", "Bahr", searches=("spotdl",), seconds=seconds)
    else:
        with pytest.raises(NoSameSongError, match="other letters"):
            resolve_and_download(cfg, "", "Mira Vale", "Bahr", searches=("spotdl",), seconds=seconds)


def test_import_names_the_way_out(
    cfg: MusicConfig, found: Downloaders, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing is found at all."""
    playlist = tmp_path / "Party.m3u8"
    playlist.write_text("#EXTM3U\n#EXTINF:-1,Juno Reed - Tide\nJuno Reed - Tide.mp3\n", encoding="utf-8")
    found.set(youtube=[LIVE])
    assert cli(cfg, "--json", "import", str(playlist), "--yt") == 1
    envelope = json.loads(capsys.readouterr().out)
    [failed] = envelope["data"]["imports"][0]["failed"]
    assert failed["song"] == "Juno Reed - Tide" and failed["choices"][0]["url"] == URL + LIVE["id"]
    assert "musicctl add" not in envelope["meta"]["warnings"][0]
    cli(cfg, "import", str(playlist), "--yt")
    command = ["musicctl", "add", URL + LIVE["id"], "--artist=Juno Reed", "--title=Tide", "-p", "Party"]
    assert f"\n  {command_line(command)}\n" in capsys.readouterr().err
    assert (failed["artist"], failed["title"]) == ("Juno Reed", "Tide")
    found.set()
    capsys.readouterr()
    cli(cfg, "import", str(playlist), "--yt")
    assert "add LINK" in capsys.readouterr().err


def test_another_video_with_the_names_of_a_failed_row_is_found_by_the_next_import(
    cfg: MusicConfig, found: Downloaders, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    playlist = tmp_path / "Party.m3u8"
    playlist.write_text("#EXTM3U\n#EXTINF:-1,Juno Reed - Tide\nJuno Reed - Tide.mp3\n", encoding="utf-8")
    found.set(youtube=[LIVE])

    def import_it() -> dict[str, Any]:
        capsys.readouterr()
        cli(cfg, "--json", "import", str(playlist), "--yt")
        report: dict[str, Any] = json.loads(capsys.readouterr().out)["data"]["imports"][0]
        return report

    [failed] = import_it()["failed"]
    names = [f"--artist={failed['artist']}", f"--title={failed['title']}"]
    assert cli(cfg, "add", failed["choices"][0]["url"], *names, "-p", "Party") == 0
    again = import_it()
    assert (again["in_library"], again["failed"]) == (1, [])


class Spotify:
    """A playlist there, whose songs the stand-in for spotDL writes."""

    name = "spotify"

    def __init__(self, *songs: RemoteTrack) -> None:
        self.songs = list(songs)

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def fetch(self, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
        return [replace(song, trouble=Trouble()) for song in self.songs]

    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: StepProgress = no_progress
    ) -> list[Path]:
        return download_tracks(find_spotdl(), cfg, tracks, workdir, progress)


def test_sync_loses_no_song_silently(
    cfg: MusicConfig, found: Downloaders, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    After three failures it is not tried, but named. With another video, as the command says, the sync
    knows the file, and nothing is missing any more.
    """
    tide = replace(remote("Tide", 200), artists=("Juno Reed", "Mira Vale"))
    source = Spotify(tide, remote("Harbour", 200))
    monkeypatch.setitem(SOURCES._items, "spotify", source)
    found.set(spotdl=[spotify("Tide", seconds=1200) | {"artist": "Juno Reed, Mira Vale"}, spotify("Harbour")])

    def sync(*options: str) -> tuple[int, dict[str, Any], list[str]]:
        capsys.readouterr()
        code = cli(cfg, "--json", *options, "sync", "spotify")
        envelope = json.loads(capsys.readouterr().out)
        return code, envelope["data"]["reports"][0], envelope["meta"]["warnings"]

    def doctor() -> list[dict[str, Any]]:
        capsys.readouterr()
        cli(cfg, "--json", "doctor", "--only", "missing-songs")
        findings: list[dict[str, Any]] = json.loads(capsys.readouterr().out)["data"]["findings"]
        return findings

    names = ["--artist=Juno Reed, Mira Vale", "--title=Tide", "-p", "Mix"]
    command = command_line(["musicctl", "add", URL + "spotdlvideo", *names])
    code, report, warnings = sync()
    [missing] = report["not_downloaded"]
    assert code == 1 and "seconds longer" in missing["why"] and missing["command"] == command
    assert (missing["song"], missing["url"]) == ("Juno Reed, Mira Vale - Tide", URL + "spotdlvideo")
    assert (missing["playlist"], missing["skipped"]) == ("Mix", False)
    assert (missing["artist"], missing["title"]) == ("Juno Reed, Mira Vale", "Tide")
    assert any(command in warning for warning in warnings)
    assert sync()[1]["not_downloaded"] == sync()[1]["not_downloaded"] == [missing]
    calls = len(found.calls())
    for options in ((), ("--dry-run",)):
        assert sync(*options)[1]["not_downloaded"] == [missing | {"skipped": True}]
    assert len(found.calls()) == calls
    [finding] = doctor()
    assert command in finding["message"] and finding["song"] | {"skipped": False, "later": False} == missing

    found.set(youtube=[RIGHT])
    assert cli(cfg, "add", URL + RIGHT["id"], *names) == 0
    assert sync()[1]["not_downloaded"] == [] and doctor() == []
    entries = [entry.filename for entry in PlaylistStore(cfg).load("Mix")]
    assert sorted(entries) == ["Juno Reed - Harbour.mp3", "Juno Reed, Mira Vale - Tide.mp3"]


def test_a_missing_song_that_left_its_playlist(cfg: MusicConfig, found: Downloaders) -> None:
    """The others were not read."""
    app = open_app(cfg)

    def sync(source: Spotify, *queries: str) -> list[str]:
        SyncEngine(cfg, app.store, app.sinks, source).run(FetchRequest(queries), SyncOptions())
        return [failure.label for failure in FailureLog(cfg.state_dir).items.values()]

    found.set(spotdl=[spotify("Harbour")])
    assert sync(Spotify(remote("Tide", 200), remote("Harbour", 200))) == ["Juno Reed - Tide"]
    assert sync(Spotify(remote("Harbour", 200)), "one playlist") == ["Juno Reed - Tide"]
    assert sync(Spotify(remote("Harbour", 200))) == []


def test_failures_of_older_versions_are_read(cfg: MusicConfig) -> None:
    """They do not say which source asked for them: a complete fetch without the song drops them too."""
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    old = {"x": {"label": "Juno Reed - Tide", "count": 3, "last_attempt": "2026-12-01T00:00:00+00:00"}}
    (cfg.state_dir / "download_failures.json").write_text(json.dumps(old), encoding="utf-8")
    [failure] = FailureLog(cfg.state_dir).items.values()
    assert failure.describe() == "Juno Reed - Tide: it could not be downloaded."

    app = open_app(cfg)
    source = Spotify(remote("Harbour", 200))
    (cfg.tracks_dir / "Juno Reed - Harbour.mp3").write_bytes(b"")
    for queries, left in ((("one playlist",), 1), ((), 0)):
        SyncEngine(cfg, app.store, app.sinks, source).run(FetchRequest(queries), SyncOptions())
        assert len(FailureLog(cfg.state_dir).items) == left


def test_songs_without_a_link_are_named(cfg: MusicConfig, found: Downloaders) -> None:
    """A playlist with nothing else keeps its copy here. It is still there on Spotify."""
    app = open_app(cfg)
    own = replace(remote("Demo Tape", 200), source_id="", url="")

    def sync(*songs: RemoteTrack) -> list[dict[str, Any]]:
        engine = SyncEngine(cfg, app.store, app.sinks, Spotify(*songs))
        return engine.run(FetchRequest(), SyncOptions()).not_downloaded

    found.set(spotdl=[spotify("Harbour")])
    [missing] = sync(remote("Harbour", 200), own, replace(own, playlist="Other"))
    assert missing["song"] == "Juno Reed - Demo Tape" and missing["skipped"]
    assert missing["why"] == "Spotify has no link for it, perhaps a file of your own"
    assert "LINK" in missing["command"] and not FailureLog(cfg.state_dir).items
    before = app.store.load("Mix")
    assert len(sync(own)) == 1 and app.store.load("Mix") == before
    sync(remote("Harbour", 200))
    engine = SyncEngine(
        cfg, app.store, app.sinks, Spotify(own, replace(remote("Harbour", 200), playlist="Other"))
    )
    engine.run(FetchRequest(), SyncOptions(remove_deleted_playlists=True))
    assert app.store.load("Mix") == before
    (cfg.tracks_dir / "Juno Reed - Demo Tape.mp3").write_bytes(b"")
    assert sync(remote("Harbour", 200), own) == []
    assert "Juno Reed - Demo Tape.mp3" in [entry.filename for entry in app.store.load("Mix")]


def test_a_song_with_a_link_but_no_id_is_named_too(cfg: MusicConfig, found: Downloaders) -> None:
    app = open_app(cfg)
    engine = SyncEngine(cfg, app.store, app.sinks, Spotify(replace(remote("Tide", 200), source_id="")))
    [missing] = engine.run(FetchRequest(), SyncOptions()).not_downloaded
    assert missing["song"] == "Juno Reed - Tide" and not missing["skipped"]
