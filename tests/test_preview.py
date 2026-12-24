"""Listening to songs that are not in the library: with a real mpv, a fake yt-dlp and no network."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.jobs import Job, JobCancelled
from musicctl.core.models import PlaylistEntry
from musicctl.download import spotdl_env
from musicctl.download.providers import video_url
from musicctl.errors import MusicctlError, UsageError
from musicctl.services import last_played, player_settings, queue, suggestions, watch
from musicctl.services.control import MpvControl, act, preview, status
from musicctl.services.control.preview import why
from musicctl.services.listening import Playback
from musicctl.services.place import Place, Source
from musicctl.services.player import Started, started_players
from musicctl.services.suggestions import Recommendation
from tests.conftest import executable, silent, wait_for
from tests.test_real_mpv import run, until

URL = "https://music.youtube.com/watch?v="
ONE, TWO, GONE = f"{URL}aaaaaaaaaaa", f"{URL}bbbbbbbbbbb", f"{URL}ggggggggggg"
PNG = b"\x89PNG\r\n\x1a\n1"

YTDLP = """#!{python}
import json, sys, time
link = sys.argv[-1]
if "ggggggggggg" in link:
    sys.exit("ERROR: [youtube] ggggggggggg: Video unavailable")
if "sssssssssss" in link:
    time.sleep(60)
video = link[-11:]
stream = {{"format_id": "1", "url": "{server}/song.wav", "protocol": "http", "ext": "wav",
    "acodec": "pcm", "vcodec": "none"}}
print(json.dumps({{"id": video, "title": "Some video", "extractor": "youtube", "webpage_url": link,
    "duration": 100, "formats": [stream], "requested_downloads": [stream], **stream}}))
"""


def song(url: str, label: str, **more: Any) -> Recommendation:
    artist, _, title = label.partition(" - ")
    return Recommendation(artist, title, url[-11:], url, "Seed - Song", **more)


@pytest.fixture
def stream(mix: Path, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """`mix` with a yt-dlp that finds every song at a server of this test."""
    folder = tmp_path_factory.mktemp("stream")
    silent(folder / "song.wav", 100)

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ytdlp = mix / "bin" / "yt-dlp"
    ytdlp.write_text(YTDLP.format(python=sys.executable, server=f"http://127.0.0.1:{server.server_port}"))
    executable(ytdlp)
    yield mix
    server.shutdown()


def files(folder: Path) -> set[Path]:
    """Those that stay: no locks, and not the one that mpv is writing at the moment."""
    passing = (".lock", last_played.UNFINISHED)
    return {path for path in folder.rglob("*") if path.is_file() and not path.name.endswith(passing)}


def saved_place(cfg: MusicConfig) -> Place:
    return last_played._saved(cfg.state_dir / last_played.FILENAME)


def place_of_the_paused(cfg: MusicConfig, list_player: Started) -> Place:
    """The saved place, once it is where `list_player` stands: mpv says that it is paused before it saves."""
    [stands_at] = MpvControl(cfg, list_player).ask(("get_property", "time-pos"))
    deadline = time.monotonic() + 10
    while (place := saved_place(cfg)).seconds != stands_at:
        assert time.monotonic() < deadline, (place, stands_at)
        time.sleep(0.02)
    return place


def test_a_preview_plays_beside_the_list_which_waits(stream: Path, cfg: MusicConfig) -> None:
    """The place is that of the list that waits. Nobody has recommended the video."""
    assert run(stream, "-q", "play", "Mix", "--background", "--start", "2") == 0
    act(cfg, "seek", 50)
    act(cfg, "pause")
    act(cfg, "resume")
    suggestions.keep(cfg.state_dir, [song(ONE, "Alif, Ba - Song - Live")])
    wait_for((cfg.state_dir / last_played.FILENAME).is_file)
    before = files(stream)
    [list_player] = started_players(cfg)

    assert run(stream, "-q", "play", "--background", "--url", ONE, TWO) == 0
    waits_at = place_of_the_paused(cfg, list_player)
    now = status(cfg)
    assert (now.preview, now.url, now.file, now.source) == (True, ONE, None, None)
    assert (now.state, now.artist, now.title) == ("playing", "Alif, Ba", "Song - Live")
    assert (now.shuffle, now.shuffle_modes, now.repeat, now.queue_version) == (None, (), None, None)
    assert (now.has_previous, now.has_next) == (False, True)
    listing = queue.read(cfg)
    assert listing and listing.place.source == Source("playlist", "Mix")

    assert act(cfg, "next").url == TWO
    until(cfg, lambda now: now.title == "Some video")
    assert saved_place(cfg) == waits_at
    now = act(cfg, "stop")
    assert (now.preview, now.title, now.state) == (False, "Two", "paused")
    assert 45 < (now.position or 0) < 60
    assert act(cfg, "resume").source == Source("playlist", "Mix")
    assert files(stream) - before <= {cfg.state_dir / player_settings.FILENAME}


def test_the_music_goes_on_when_a_preview_fails(
    stream: Path, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(stream, "-q", "play", "Mix", "--background") == 0
    assert run(stream, "play", "--background", "--url", GONE) == 1
    assert "This song is blocked or gone on YouTube." in capsys.readouterr().err
    assert status(cfg).state == "playing" and len(started_players(cfg)) == 1


def test_a_preview_can_be_cancelled_while_it_loads(stream: Path, cfg: MusicConfig) -> None:
    assert run(stream, "-q", "play", "Mix", "--background") == 0
    job = Job()
    threading.Timer(1, job.cancel).start()
    began = time.monotonic()
    with job.active(), pytest.raises(JobCancelled):
        preview(cfg, [(f"{URL}sssssssssss", "Slow")], None, background=True)
    assert time.monotonic() - began < 8
    assert status(cfg).state == "playing" and not any(p.preview for p in started_players(cfg))


def test_another_preview_or_list_takes_the_place_of_a_preview(stream: Path, cfg: MusicConfig) -> None:
    assert run(stream, "-q", "play", "--background", "--url", ONE) == 0
    act(cfg, "volume", 30)
    assert run(stream, "-q", "play", "--background", "--url", TWO) == 0
    [started] = started_players(cfg)
    assert started.preview and status(cfg).volume == 30
    assert run(stream, "-q", "play", "Mix", "--background") == 0
    [started] = started_players(cfg)
    assert not started.preview and status(cfg).volume == 30


def test_a_preview_is_no_play(cfg: MusicConfig, stream: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(stream, "-q", "play", "--background", "--url", ONE) == 0
    [started] = started_players(cfg)
    heard = {started.pid: Playback("mpv", "A", "B"), 1: Playback("vlc", "C", "D")}
    monkeypatch.setattr(watch, "read_players", lambda names, tracks: heard)
    assert watch._heard(cfg, ["mpv", "vlc"]) == {1: heard[1]}


@pytest.mark.parametrize(
    "url",
    [
        *("file:///etc/passwd", "--script=/x.lua", "https://example.com/watch?v=aaaaaaaaaaa"),
        *("https://www.youtube.com/playlist?list=PL1", "https://open.spotify.com/track/1", ""),
        *(f"{ONE}\nfile:///etc/passwd", "https://music.youtube.com.evil.example/watch?v=aaaaaaaaaaa"),
        *("https://youtu.be/short", "https://www.youtube.com/watch?v=aaaaaaaaaaa/../x", "ytdl://aaaaaaaaaaa"),
    ],
)
def test_only_videos_are_played(sandbox: Path, url: str) -> None:
    with pytest.raises(UsageError):
        video_url(url)
    assert run(sandbox, "play", "--background", f"--url={url}") == 2


def test_an_address_is_brought_into_one_form() -> None:
    for url in (
        "http://youtu.be/aaaaaaaaaaa?t=5",
        "https://www.youtube.com/watch?list=RD1&v=aaaaaaaaaaa&i=2",
    ):
        assert video_url(url) == ONE


@pytest.mark.parametrize("words", [["Mix"], ["--resume"], ["--shuffle=on"], ["--player", "vlc"], ["--next"]])
def test_a_preview_takes_no_other_options(sandbox: Path, words: list[str]) -> None:
    assert run(sandbox, "play", *words, "--background", "--url", ONE) == 2


def test_without_ytdlp_it_says_how_to_get_it(mix: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(mix, "play", "--background", "--url", ONE) == 1
    assert "yt-dlp is not installed.\n  musicctl setup" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("ERROR: [youtube] x: Unable to download API page: Failed to resolve host name", "network"),
        ("<urlopen error [Errno -3] Temporary failure in name resolution>", "network"),
        ("ERROR: [youtube] x: Private video. Sign in", "blocked or gone"),
        ("ERROR: [youtube] x: Requested format is not available.", "too old for YouTube"),
    ],
)
def test_a_failed_preview_says_what_can_be_done(printed: str, said: str) -> None:
    assert said in str(why(printed))


def test_an_old_ytdlp_leads_to_the_way_to_update_it() -> None:
    advice = "Requested format is not available; please report this issue on GitHub. Update with yt-dlp -U"
    error = why(f"ERROR: [youtube] x: {advice}\n[ytdl_hook] failed")
    assert error.action == "update_programs" and "-U" not in str(error)
    assert "([youtube] x: Requested format is not available)" in str(error)


def test_the_last_suggestions_have_pictures_of_known_hosts_only(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    class Reply:
        def __enter__(self) -> Reply:
            return self

        def __exit__(self, *args: object) -> None: ...

        def read(self, size: int) -> bytes:
            return PNG

    def urlopen(address: str, timeout: float) -> Reply:
        asked.append(address)
        return Reply()

    monkeypatch.setattr(suggestions.urllib.request, "urlopen", urlopen)
    good = "https://i.ytimg.com/a.jpg"
    songs = [
        song(ONE, "A - One", thumbnail=good, duration=5),
        song(TWO, "B - Two", thumbnail="http://i.ytimg.com/b.jpg"),
        song(GONE, "C - Gone", thumbnail="https://evilytimg.com/c.jpg"),
    ]
    suggestions.keep(cfg.state_dir, songs)
    assert asked == [good] and suggestions.last(cfg.state_dir) == songs
    picture = suggestions.picture(cfg.state_dir, ONE[-11:])
    assert picture and picture.read_bytes() == PNG
    suggestions.keep(cfg.state_dir, songs[1:])
    assert not picture.exists()


def test_a_dismissed_song_does_not_come_back(sandbox: Path, cfg: MusicConfig) -> None:
    """Another video of a dismissed song is dismissed too."""
    suggestions.keep(cfg.state_dir, [song(ONE, "A - One"), song(TWO, "B - Two")])
    assert run(sandbox, "-q", "recommend", "dismiss", "https://youtu.be/aaaaaaaaaaa") == 0
    assert [s.label for s in suggestions.last(cfg.state_dir)] == ["B - Two"]
    assert suggestions.dismissed(cfg.state_dir).has(song(GONE, "a - ONE"))
    assert run(sandbox, "-q", "recommend", "restore", ONE) == 0
    assert len(suggestions.last(cfg.state_dir)) == 2
    assert run(sandbox, "recommend", "dismiss") == run(sandbox, "recommend", "last", ONE) == 2


def test_a_damaged_file_is_ignored(cfg: MusicConfig) -> None:
    cfg.state_dir.mkdir(exist_ok=True)
    for text in ("{", '[{"artist": 1}]', "3"):
        (cfg.state_dir / suggestions.LAST).write_text(text)
        (cfg.state_dir / suggestions.DISMISSED).write_text(text)
        assert suggestions.last(cfg.state_dir) == []
    with pytest.raises(MusicctlError):
        suggestions.dismiss(cfg.state_dir, ["x"])


def test_the_helper_passes_on_length_album_and_picture(tmp_path: Path) -> None:
    (tmp_path / "ytmusicapi.py").write_text(
        "class YTMusic:\n"
        "    def search(self, text, filter, limit):\n"
        "        return [{'videoId': 'aaaaaaaaaaa'}]\n"
        "    def get_watch_playlist(self, videoId, limit):\n"
        "        song = {'videoId': 'aaaaaaaaaaa', 'title': 'T', 'artists': [{'name': 'A'}]}\n"
        "        more = {'length': '1:02:03', 'album': {'name': 'L'}, 'thumbnail': [{'url': 's'}, {'url': 'b'}]}\n"
        "        return {'tracks': [song | more, song | {'album': None, 'length': None}]}\n"
    )
    helper = Path(suggestions.__file__).parent.parent / "helpers" / "ytm_radio.py"
    seeds = json.dumps([{"kind": "song", "text": "A - T"}])
    done = subprocess.run(
        [sys.executable, str(helper), seeds],
        capture_output=True,
        env=os.environ | {"PYTHONPATH": str(tmp_path)},
    )
    full, bare = json.loads(done.stdout)
    assert (full["duration"], full["album"], full["thumbnail"]) == (3723, "L", "b")
    assert (bare["duration"], bare["album"], bare["thumbnail"]) == (None, None, None)


class NoAnswer:
    """What ytmusicapi raises for the first `failing` searches; the others find nothing."""

    def __init__(self, folder: Path, error: str, failing: int) -> None:
        (folder / "ytmusicapi.py").write_text(
            "count = 0\n"
            "class YTMusic:\n"
            "    def search(self, text, filter, limit):\n"
            "        global count\n"
            "        count += 1\n"
            f"        if count <= {failing}:\n"
            f"            raise OSError({error!r})\n"
            "        return []\n"
        )
        self.folder = folder

    def run(self, script: Path, *args: str, **_: object) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(script), *args]
        return subprocess.run(
            command, capture_output=True, text=True, env=os.environ | {"PYTHONPATH": str(self.folder)}
        )


UNRESOLVED = "Failed to resolve 'music.youtube.com' ([Errno -2] Name or service not known)"


@pytest.mark.parametrize(
    ("error", "failing", "said"),
    [
        (UNRESOLVED, 9, "YouTube does not answer. Is there a network?"),
        ("HTTP 429", 9, "YouTube Music does not answer: HTTP 429"),
        (UNRESOLVED, 1, None),
    ],
)
@pytest.mark.parametrize("command", [["recommend"], ["recommend", "--daily"]])
def test_no_answer_is_not_no_songs(
    cfg: MusicConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
    error: str,
    failing: int,
    said: str | None,
) -> None:
    monkeypatch.setattr(spotdl_env, "RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(spotdl_env, "run_in_spotdl_env", NoAnswer(tmp_path, error, failing).run)
    open_app(cfg).store.save("Liked", [PlaylistEntry(60, "A - One", "../Tracks/A - One.mp3")])
    seeds = ["--seed", "A - One", "A - Two"]
    assert main(["-c", str(cfg.path), *command, *seeds]) == 1
    printed = capsys.readouterr().err
    assert ("o new " in printed) is (said is None), printed
    assert said is None or said in printed
