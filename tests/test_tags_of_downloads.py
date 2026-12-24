"""What a download is called: as it was asked for, and not as its video. No network."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import urllib.request
from contextlib import nullcontext
from functools import partial
from pathlib import Path

import pytest
from mutagen.id3 import APIC, ID3

from musicctl.core.cleaning import clean_song
from musicctl.core.config import MusicConfig
from musicctl.core.lock import library_lock
from musicctl.core.store import PlaylistStore
from musicctl.core.tag_writing import write_cover, write_fields
from musicctl.download import resolve_and_download
from musicctl.helpers import HELPERS_DIR
from musicctl.ops.tracks import localize
from musicctl.services.suggestions import Recommendation
from musicctl.smart.tags import read_tags
from musicctl.tagging.fill import _cleaned
from musicctl.ui.progress import ProgressTracker
from tests.fake_downloaders import Downloaders, video

FAN = video("fan", "Ed Case - Better Late Than Never.wmv", "DJDreamer1983")
JPEG = b"\xff\xd8\xff" + bytes(20)
SMALL = "https://lh3.googleusercontent.com/abc=w120-h120-l90-rj"


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    fake = Downloaders(tmp_path / "bin", monkeypatch)
    fake.set(youtube=[FAN, video("own", "Harbour - Reprise", "JunoReedVEVO") | {"artist": "Juno Reed"}])
    return fake


def link(ident: str) -> str:
    return f"https://music.youtube.com/watch?v={ident.ljust(11, '0')}"


def test_a_suggestion_keeps_its_names_and_gets_its_cover(
    cfg: MusicConfig, web: Downloaders, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: asked.append(url) or io.BytesIO(JPEG))
    song = Recommendation(
        "Ed Case, Mia Lane", "Better Late Than Never", "x", link("fan"), "", 200, "Late", SMALL
    )
    progress = ProgressTracker(1, enabled=False)
    [entry], refused = localize(PlaylistStore(cfg), [song.wanted()], False, progress, nullcontext)
    path = cfg.tracks_dir / entry.filename
    tags = read_tags(path)
    assert (tags.artist, tags.title, tags.album) == ("Ed Case, Mia Lane", "Better Late Than Never", "Late")
    assert (entry.label, refused) == ("Ed Case, Mia Lane - Better Late Than Never", [])
    assert asked == ["https://lh3.googleusercontent.com/abc=w544-h544-l90-rj"]
    assert [picture.data for picture in ID3(path).getall("APIC")] == [JPEG]


@pytest.mark.parametrize(
    ("picture", "is_asked"),
    [
        (SMALL, True),
        ("https://i.ytimg.com/vi/x/a.jpg", False),
        ("https://pictures.example/abc=w120-h120", False),
        ("https://lh3.googleusercontent.com.example/abc=w120-h120", False),
        ("http://lh3.googleusercontent.com/abc=w120-h120", False),
        (None, False),
    ],
    ids=["it does not come", "of a video", "another host", "a host that looks like it", "http", "none"],
)
def test_without_a_picture_the_song_is_there_all_the_same(
    cfg: MusicConfig, web: Downloaders, monkeypatch: pytest.MonkeyPatch, picture: str | None, is_asked: bool
) -> None:
    asked = []

    def refuse(url: str, timeout: float) -> None:
        asked.append(url)
        raise TimeoutError

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    song = Recommendation("Ed Case", "Better", "x", link("fan"), "", None, "Late", picture)
    [entry], refused = localize(
        PlaylistStore(cfg), [song.wanted()], False, ProgressTracker(1, enabled=False), nullcontext
    )
    tags = read_tags(cfg.tracks_dir / entry.filename)
    assert (entry.label, tags.album, refused) == ("Ed Case - Better", "Late", [])
    assert len(asked) == is_asked, "once, and only YouTube"


@pytest.mark.parametrize(
    ("ident", "names", "label"),
    [
        ("fan", ("", ""), "Ed Case - Better Late Than Never"),
        ("fan", ("Ed Case", "Late"), "Ed Case - Late"),
        ("own", ("", ""), "Juno Reed - Harbour - Reprise"),
    ],
    ids=["the title says who sings", "both names are given", "the video knows its artist"],
)
def test_a_link(cfg: MusicConfig, web: Downloaders, ident: str, names: tuple[str, str], label: str) -> None:
    assert resolve_and_download(cfg, link(ident), *names).label == label


def test_what_is_there_already_can_be_cleaned(tmp_path: Path) -> None:
    """As version 0.1.0 left them: the name of the file is right, the tags are those of the video."""
    path = tmp_path / "Ed Case - Better Late Than Never.mp3"
    path.write_bytes(b"")
    write_fields(path, {"artist": ["DJDreamer1983"], "title": ["Ed Case - Better Late Than Never.wmv"]})
    assert _cleaned(path) == {"artist": ["Ed Case"], "title": ["Better Late Than Never"]}
    write_fields(path, {"artist": ["Mira Vale"], "title": ["Suite No. 5 - Allegro"]})
    assert _cleaned(path) == {}


def test_the_end_of_a_file_name_is_noise() -> None:
    assert clean_song("Ed Case", "Better Late Than Never.wmv") == ("Ed Case", "Better Late Than Never")
    assert clean_song("Ed Case", "Vol.4") == ("Ed Case", "Vol.4")


def test_a_new_cover_takes_the_place_of_the_old_one(tmp_path: Path) -> None:
    """That of yt-dlp has another description, which made it a second one."""
    path = tmp_path / "a.mp3"
    path.write_bytes(b"")
    frames = ID3()
    frames.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Album cover", data=JPEG))
    frames.save(path)
    write_cover(path, JPEG + b"2")
    assert [picture.data for picture in ID3(path).getall("APIC")] == [JPEG + b"2"]


def test_rather_the_song_than_its_video(tmp_path: Path) -> None:
    (tmp_path / "ytmusicapi.py").write_text(
        """class YTMusic:
    def search(self, text, filter, limit): return [{"videoId": "x"}]
    def get_watch_playlist(self, videoId, limit):
        one = {"title": "T", "artists": [{"name": "A"}]}
        song = one | {"videoId": "song", "videoType": "MUSIC_VIDEO_TYPE_ATV"}
        clip = one | {"videoId": "clip", "videoType": "MUSIC_VIDEO_TYPE_OMV"}
        return {"tracks": [clip | {"counterpart": song}, song | {"counterpart": clip}, clip]}
""",
        encoding="utf-8",
    )
    done = subprocess.run(
        [sys.executable, str(HELPERS_DIR / "ytm_radio.py"), json.dumps([{"kind": "song", "text": "A"}])],
        env=os.environ | {"PYTHONPATH": str(tmp_path)},
        capture_output=True,
        check=True,
    )
    assert [item["video_id"] for item in json.loads(done.stdout)] == ["song", "song", "clip"]


def test_a_library_that_stays_locked_costs_the_album_and_says_so(
    cfg: MusicConfig, web: Downloaders, caplog: pytest.LogCaptureFixture
) -> None:
    song = Recommendation("Ed Case", "Better", "x", link("fan"), "", None, "Late", None)
    changing = partial(library_lock, cfg.state_dir, timeout=0)
    with library_lock(cfg.state_dir):
        tracker = ProgressTracker(1, enabled=False)
        [entry], refused = localize(PlaylistStore(cfg), [song.wanted()], False, tracker, changing)
    assert (cfg.tracks_dir / entry.filename).is_file() and not refused
    assert "has no album or cover: The library is locked" in caplog.text
