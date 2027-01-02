"""`push ytmusic` takes the video that a song is, or none; and the playlist there is never empty in between."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import COMM, ID3, TIT2, TPE1, TXXX

from tarab.app import open_app
from tarab.cli import main
from tarab.core.activity import ActivityLog
from tarab.core.config import MusicConfig
from tarab.core.models import TrackResult
from tarab.ops.edit import add_track
from tarab.remotes import UNFINISHED, Base, load_base, save_base
from tarab.services import song_address
from tarab.services.song_address import VideoAddresses, read_video_id, video_id_of
from tarab.services.ytmusic import PushState
from tarab.sync.index import save_index
from tests.fake_ytmusic import YTMusic

FFMPEG = shutil.which("ffmpeg")
FILE_ID, OTHER_ID = "fileVideo01", "otherVideo1"
WATCH = "https://music.youtube.com/watch?v="

type Run = Callable[..., tuple[int, dict[str, Any]]]


@pytest.fixture
def account(cfg: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> YTMusic:
    """The playlist Mix of Alpha - One and Beta - Two (one second each), and an account with these songs."""
    for name in ("Alpha - One", "Beta - Two"):
        add_track(
            open_app(cfg).store,
            "Mix",
            TrackResult(cfg.tracks_dir / f"{name}.mp3", name, 1),
            pin=False,
            position="end",
        )
    service = YTMusic(tmp_path, monkeypatch)
    service.songs = {**service.songs, FILE_ID: "Alpha - One", OTHER_ID: "Alpha - One"}
    service.set(results={"Alpha One": ["v1"]})
    return service


@pytest.fixture
def run(sandbox: Path, account: YTMusic, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command with `--json`; returns the exit code and `data`, of `push` that of the one playlist."""

    def call(*args: str) -> tuple[int, dict[str, Any]]:
        capsys.readouterr()
        code = main(["-c", str(sandbox / "config.toml"), "--json", *args])
        answer = json.loads(capsys.readouterr().out)
        data = answer["data"] or {}
        return code, {
            **data["results"][0],
            "would": answer["meta"].get("would"),
        } if "results" in data else data

    return call


def push(run: Run, *options: str) -> tuple[int, dict[str, Any], dict[str, dict[str, Any]]]:
    code, data = run(*options, "push", "ytmusic", "Mix")
    return code, data, {song["label"]: song for song in data.get("songs", [])}


def tag(path: Path, **comments: str) -> None:
    """What the fixture has in the file only looks like a tag."""
    tags = ID3()
    for name, text in comments.items():
        tags.add(COMM(encoding=3, text=text) if name == "comment" else TXXX(encoding=3, desc=name, text=text))
    path.write_bytes(b"")
    tags.save(path)


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (f"{WATCH}{FILE_ID}", FILE_ID),
        (f"https://www.youtube.com/watch?list=PL123&v={FILE_ID}&t=3", FILE_ID),
        (f" https://youtu.be/{FILE_ID}?si=x\n", FILE_ID),
        (f"{WATCH}tooShort", ""),
        (f"{WATCH}{FILE_ID}x", ""),
        ("https://www.youtube.com/@junoreed", ""),
        ("https://www.youtube.com/playlist?list=PL123", ""),
        (f"https://example.org/watch?v={FILE_ID}", ""),
        (f"https://youtube.com.example.org/watch?v={FILE_ID}", ""),
        (f"More at {WATCH}{FILE_ID}", ""),
        ("https://[broken", ""),
        ("", ""),
    ],
)
def test_only_the_address_of_a_video_counts(text: str, found: str) -> None:
    assert video_id_of(text) == found


def test_of_several_addresses_that_of_the_download_counts(tmp_path: Path) -> None:
    path = tmp_path / "a.mp3"
    tag(path, comment=f"{WATCH}{OTHER_ID}", purl=f"{WATCH}{FILE_ID}")
    assert read_video_id(path) == FILE_ID
    tag(path, comment="https://www.youtube.com/@junoreed", Comment=f"{WATCH}{FILE_ID}")
    assert read_video_id(path) == FILE_ID


@pytest.mark.skipif(FFMPEG is None, reason="needs ffmpeg")
@pytest.mark.parametrize("field", ["purl", "comment"])
@pytest.mark.parametrize("suffix", ["mp3", "m4a", "opus", "flac", "ogg"])
def test_the_address_in_every_format(tmp_path: Path, suffix: str, field: str) -> None:
    """Written by ffmpeg, as yt-dlp does it."""
    if (suffix, field) == ("m4a", "purl"):
        pytest.skip("ffmpeg does not write this field there; yt-dlp writes the comment too")
    path = tmp_path / f"a.{suffix}"
    tags = ["-metadata", f"{field}={WATCH}{FILE_ID}"]
    source = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.2"]
    subprocess.run([str(FFMPEG), "-v", "error", *source, *tags, str(path)], check=True)
    assert read_video_id(path) == FILE_ID


def test_the_address_corrects_a_saved_match(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    """The correction looks like nothing that was added or removed there."""
    assert push(run)[0] == 0 and account.tracks == ["v1", "v2"]
    tag(cfg.tracks_dir / "Alpha - One.mp3", comment=f"{WATCH}{FILE_ID}")
    code, data, songs = push(run, "-n")
    assert (code, songs["Alpha - One"]["video_id"], songs["Alpha - One"]["was"]) == (0, FILE_ID, "v1")
    assert [change["what"] for change in data["would"]] == ["correct 1 video"]
    assert account.tracks == ["v1", "v2"] and PushState(cfg.state_dir).videos["Alpha - One.mp3"] == "v1"
    code, data, songs = push(run)
    assert (code, data["pushed"], data["corrected"], data["in_order"]) == (0, 2, 1, True)
    assert songs["Alpha - One"] == {
        "file": "Alpha - One.mp3",
        "label": "Alpha - One",
        "video_id": FILE_ID,
        "from": "file",
        "was": "v1",
        "problem": "",
    }
    assert account.tracks == [FILE_ID, "v2"]
    code, data = run("diff", "Mix", "--remote", "ytmusic")
    assert not data["only_remote"] and not data["removed_remotely"] and not data["only_local"]
    assert run("pull", "ytmusic", "Mix", "--remove")[0] == 0
    assert [e.label for e in open_app(cfg).store.load("Mix")] == ["Alpha - One", "Beta - Two"]
    assert push(run)[1]["corrected"] == 0


def test_a_sync_is_known_before_a_search(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    save_index(cfg.state_dir, {f"ytm:{OTHER_ID}": "Alpha - One.mp3"})
    assert push(run)[2]["Alpha - One"]["from"] == "sync"
    assert account.searches() == ["Beta Two"]


def old_match(cfg: MusicConfig, video_id: str) -> None:
    """As the version before wrote it, which took any first result."""
    cfg.state_dir.mkdir(exist_ok=True)
    text = json.dumps({"playlists": {}, "videos": {"Alpha - One.mp3": video_id}})
    (cfg.state_dir / "ytmusic_push.json").write_text(text)


def test_a_match_of_the_old_search_is_checked_once(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    old_match(cfg, "v3")
    song = push(run)[2]["Alpha - One"]
    assert (song["video_id"], song["from"], song["was"]) == ("v1", "search", "v3")
    assert account.searches()
    assert push(run)[2]["Alpha - One"]["was"] is None
    assert not account.searches()


def test_a_right_match_of_the_old_search_stays(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    old_match(cfg, OTHER_ID)
    account.set(results={"Alpha One": ["v1", OTHER_ID]})
    song = push(run)[2]["Alpha - One"]
    assert (song["video_id"], song["was"]) == (OTHER_ID, None)


@pytest.mark.parametrize(
    ("name", "facts", "why"),
    [
        ("Alpha - One (Live)", {}, "“live”"),
        ("Alpha - One (Official Live Video)", {}, "“live”"),
        ("Cover Band - One", {}, "another artist"),
        ("Alpha - One", {"seconds": 60}, "59 seconds longer"),
        ("Alpha - One", {"album": "Live at Sea"}, "“live”"),
    ],
)
def test_the_first_result_is_wrong(
    cfg: MusicConfig, account: YTMusic, run: Run, name: str, facts: dict[str, Any], why: str
) -> None:
    account.songs = {**account.songs, "wrong": name}
    account.set(results={"Alpha One": ["wrong", "v1"]}, facts={"wrong": facts})
    assert push(run)[2]["Alpha - One"]["video_id"] == "v1"
    PushState(cfg.state_dir).path.unlink()
    account.set(results={"Alpha One": ["wrong"]})
    code, data, songs = push(run)
    assert (code, data["pushed"], data["not_found"]) == (1, 1, 1)
    assert songs["Alpha - One"]["video_id"] is None and why in songs["Alpha - One"]["problem"]
    assert account.tracks == ["v2"]


def test_names_in_arabic(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    """What the fixture has in the file only looks like a tag."""
    artist, title = "\u0645\u064a\u0631\u0627", "\u0623\u063a\u0646\u064a\u0629"
    path = cfg.tracks_dir / "Alpha - One.mp3"
    tags = ID3()
    tags.add(TPE1(encoding=3, text=artist))
    tags.add(TIT2(encoding=3, text=title))
    path.write_bytes(b"")
    tags.save(path)
    account.songs = {**account.songs, "ar": f"{artist} - \u0627\u063a\u0646\u064a\u0647"}
    account.set(results={f"{artist} {title}": ["v3", "ar"]})
    assert push(run)[2]["Alpha - One"]["video_id"] == "ar"


@pytest.mark.parametrize("how", ["refused", "dead", "unlisted"])
def test_a_video_that_is_gone(cfg: MusicConfig, account: YTMusic, run: Run, how: str) -> None:
    """
    YouTube refuses it, shows it greyed out or only counts it. Another one of the same song is found once.

    The first video was the right one. Nobody can remove what YouTube does not list. It is not tried again.
    """
    tag(cfg.tracks_dir / "Alpha - One.mp3", comment=f"{WATCH}{FILE_ID}")
    account.set(**{how: [FILE_ID]})
    code, _, songs = push(run)
    assert (code, songs["Alpha - One"]["video_id"], songs["Alpha - One"]["from"]) == (0, "v1", "search")
    assert songs["Alpha - One"]["was"] is None
    stays = [FILE_ID] if how == "unlisted" else []
    assert account.tracks == [*stays, "v1", "v2"]
    account.set(log=[])
    assert sorted(account.searches()) == ["Alpha One", "Beta Two"]
    assert push(run)[0] == 0
    assert [entry[0] for entry in account.get("log")] == ["add", "remove"]
    assert not account.searches()

    account.set(**{how: [FILE_ID, "v1"]})
    code, _, songs = push(run)
    assert code == 1 and "does not take the video" in songs["Alpha - One"]["problem"]
    assert "v2" in account.tracks


def test_nothing_fits_at_all(account: YTMusic, run: Run) -> None:
    """The playlist there stays as it is, instead of being emptied."""
    account.set(results={"Alpha One": [], "Beta Two": []}, exists=True, tracks=["v3"])
    code, data, songs = push(run)
    assert (code, data["pushed"]) == (1, 0) and account.tracks == ["v3"]
    assert "finds nothing" in songs["Beta - Two"]["problem"]


def test_a_push_that_breaks_off_between_adding_and_removing(
    cfg: MusicConfig, account: YTMusic, run: Run
) -> None:
    """There may be too many for a moment, never none."""
    assert push(run)[0] == 0
    account.set(breaks="remove")
    assert push(run)[0] == 1
    assert account.tracks[:2] == ["v1", "v2"] and set(account.tracks) == {"v1", "v2"}
    assert run("pull", "ytmusic", "Mix", "--remove")[0] == 0
    assert len(open_app(cfg).store.load("Mix")) == 2
    account.set(breaks="")
    assert push(run)[0] == 0
    assert account.tracks == ["v1", "v2"]


def test_a_login_that_ended_changes_nothing(
    sandbox: Path, cfg: MusicConfig, account: YTMusic, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    The message does not say that YouTube does not take the songs, and none of them is noted as gone. The
    new, empty playlist is deleted.
    """
    account.set(breaks="add")
    assert main(["-c", str(sandbox / "config.toml"), "push", "ytmusic", "Mix"]) == 1
    assert "HTTP 401" in capsys.readouterr().err
    assert not account.exists
    assert PushState(cfg.state_dir).gone.items == {}


def test_youtube_shows_another_id_for_the_same_song(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    account.songs = {**account.songs, "video": "AlphaTV - One, the official video"}
    account.set(shown_as={"v1": "video"})
    code, data, songs = push(run)
    assert (code, data["in_order"], songs["Alpha - One"]["video_id"]) == (0, True, "v1")
    code, data = run("diff", "Mix", "--remote", "ytmusic")
    assert not data["only_remote"] and not data["removed_remotely"]
    assert push(run)[1]["corrected"] == 0


def test_dry_run_tells_all_and_changes_nothing(
    sandbox: Path, cfg: MusicConfig, account: YTMusic, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    tag(cfg.tracks_dir / "Alpha - One.mp3", comment=f"{WATCH}{FILE_ID}")
    account.set(results={"Beta Two": []})
    code, data, songs = push(run, "-n")
    assert code == 0 and not account.exists and not PushState(cfg.state_dir).path.exists()
    assert [change["what"] for change in data["would"]] == ["create the private playlist Mix with 1 song"]
    assert songs["Beta - Two"]["problem"]
    capsys.readouterr()
    assert main(["-c", str(sandbox / "config.toml"), "-n", "push", "ytmusic", "Mix"]) == 0
    said = capsys.readouterr().out.splitlines()
    assert f"    Alpha - One: {WATCH}{FILE_ID} (from the file)" in said
    assert "    Beta - Two: left out, YouTube Music finds nothing for it" in said


def test_files_are_read_once(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Each takes time on a slow disk. One that changes is read again, others of the library never.

    Only the size tells the change.
    """
    read: list[str] = []
    real = read_video_id

    def spy(path: Path) -> str:
        read.append(path.name)
        return real(path)

    monkeypatch.setattr(song_address, "read_video_id", spy)
    path = cfg.tracks_dir / "Alpha - One.mp3"
    for _ in range(2):
        addresses = VideoAddresses(cfg.state_dir)
        assert addresses.get(path) == addresses.get(cfg.tracks_dir / "missing.mp3") == ""
        addresses.save()
    assert read == [path.name]
    before = path.stat()
    tag(path, comment=f"{WATCH}{FILE_ID}")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert VideoAddresses(cfg.state_dir).get(path) == FILE_ID
    assert read == [path.name] * 2


def test_the_sink_names_what_it_left_out(
    sandbox: Path, account: YTMusic, capsys: pytest.CaptureFixture[str]
) -> None:
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + "\n[sinks.ytmusic]\nenabled = true\n")
    account.set(results={"Beta Two": []})
    main(["-c", str(config), "refresh"])
    said = capsys.readouterr().err
    assert "'Beta - Two' of 'Mix' was left out: YouTube Music finds nothing for it" in said
    assert "__PROGRESS__" not in said


def test_a_video_is_tried_again_after_a_month(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    """The answer of YouTube does not tell a deleted video from a fault that passes."""
    tag(cfg.tracks_dir / "Alpha - One.mp3", comment=f"{WATCH}{FILE_ID}")
    account.set(refused=[FILE_ID])
    assert push(run)[2]["Alpha - One"]["video_id"] == "v1"
    account.set(refused=[])
    assert push(run)[2]["Alpha - One"]["video_id"] == "v1"
    gone = PushState(cfg.state_dir).gone
    gone.now -= timedelta(days=31)
    gone.miss(FILE_ID)
    gone.save()
    assert push(run)[2]["Alpha - One"]["video_id"] == FILE_ID


@pytest.mark.parametrize("new", [True, False])
def test_youtube_shows_it_one_moment_later(cfg: MusicConfig, account: YTMusic, run: Run, new: bool) -> None:
    if not new:
        account.set(exists=True, tracks=["v3", "v4"])
        save_base(cfg.state_dir, "ytmusic", "Mix", Base("PL1"))
    account.set(late=1)
    code, data, _ = push(run)
    assert (code, data["pushed"], data["confirmed"], data["in_order"]) == (0, 2, True, True)
    assert load_base(cfg.state_dir, "ytmusic", "Mix").tracks == {
        "Alpha - One.mp3": "v1",
        "Beta - Two.mp3": "v2",
    }


def test_youtube_does_not_show_it_yet(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    """
    As many songs as were sent, but the old ones: nothing is concluded, and nothing sent again.

    Half of the playlist is no removal by the user.
    """
    assert push(run)[0] == 0
    tag(cfg.tracks_dir / "Alpha - One.mp3", comment=f"{WATCH}{FILE_ID}")
    account.set(late=10, log=[])
    code, data, songs = push(run)
    assert (code, data["pushed"], data["confirmed"], data["in_order"]) == (0, 2, False, None)
    assert songs["Alpha - One"]["video_id"] == FILE_ID and not songs["Alpha - One"]["problem"]
    assert [entry[0] for entry in account.get("log")] == ["add", "remove"]
    assert PushState(cfg.state_dir).gone.items == {}
    assert load_base(cfg.state_dir, "ytmusic", "Mix").hidden == UNFINISHED

    account.set(late=0, before=None, tracks=["v2"])
    assert run("pull", "ytmusic", "Mix", "--remove")[1]
    assert [e.label for e in open_app(cfg).store.load("Mix")] == ["Alpha - One", "Beta - Two"]
    assert push(run)[1]["confirmed"] is True
    assert account.tracks == [FILE_ID, "v2"]


@pytest.mark.parametrize("how", [{"late": 10}, {"unseen": ["v1"]}, {"unseen": ["v1"], "no_count": True}])
def test_only_a_part_is_shown(cfg: MusicConfig, account: YTMusic, run: Run, how: dict[str, Any]) -> None:
    """A new playlist whose songs are neither listed nor counted yet."""
    account.set(**how)
    code, data, _ = push(run)
    assert (code, data["confirmed"], data["not_found"]) == (0, False, 0)
    assert PushState(cfg.state_dir).gone.items == {}


def test_no_room_for_old_and_new_together(
    sandbox: Path, cfg: MusicConfig, account: YTMusic, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    """`pull` still knows what was removed."""
    assert push(run)[0] == 0
    base = load_base(cfg.state_dir, "ytmusic", "Mix")
    there = ["v3"] * 4999
    account.set(tracks=there, log=[])
    assert main(["-c", str(sandbox / "config.toml"), "push", "ytmusic", "Mix"]) == 1
    said = capsys.readouterr().err
    assert "4999 songs on YouTube Music and 2 here" in said and "nothing was changed" in said
    assert account.tracks == there and account.get("log") == []
    assert load_base(cfg.state_dir, "ytmusic", "Mix") == base


def test_an_old_hidden_song_does_not_stand_for_a_late_one(
    cfg: MusicConfig, account: YTMusic, run: Run
) -> None:
    """The number of songs is right then, but by chance."""
    account.set(exists=True, tracks=["v3"], unlisted=["v3"], unseen=["v1"])
    save_base(cfg.state_dir, "ytmusic", "Mix", Base("PL1"))
    code, data, _ = push(run)
    assert (code, data["confirmed"], data["not_found"]) == (0, False, 0)
    assert PushState(cfg.state_dir).gone.items == {}


def test_nobody_can_tell_which_one_is_gone(cfg: MusicConfig, account: YTMusic, run: Run) -> None:
    """One song has another name there, one is only counted."""
    account.songs = {**account.songs, "video": "AlphaTV - One, the official video"}
    account.set(shown_as={"v1": "video"}, unlisted=["v2"])
    assert push(run)[1]["confirmed"] is False
    assert PushState(cfg.state_dir).gone.items == {}


def test_a_count_that_is_late_is_no_problem(
    sandbox: Path, account: YTMusic, capsys: pytest.CaptureFixture[str]
) -> None:
    """For a moment YouTube counts more songs than it lists."""
    account.set(lose_page=2)
    capsys.readouterr()
    assert main(["-c", str(sandbox / "config.toml"), "--json", "push", "ytmusic", "Mix"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["data"]["results"][0]["confirmed"] and answer["meta"]["warnings"] == []


def test_songs_that_are_left_out_are_the_reason_and_named_once(
    sandbox: Path, cfg: MusicConfig, account: YTMusic, capsys: pytest.CaptureFixture[str]
) -> None:
    track = TrackResult(cfg.tracks_dir / "Alpha - One.mp3", "Alpha - One", 1)
    add_track(open_app(cfg).store, "Other", track, pin=False, position="end")
    account.songs = {**account.songs, "wrong": "Cover Band - One"}
    account.set(results={"Alpha One": ["wrong"]})
    capsys.readouterr()
    assert main(["-c", str(sandbox / "config.toml"), "--json", "push", "ytmusic", "Mix", "Other"]) == 1
    why = json.loads(capsys.readouterr().out)["error"]["message"]
    assert why == ("YouTube Music has no match for 1 song, so it was left out:\nAlpha - One (in Mix, Other)")
    entry = ActivityLog(cfg.state_dir).entries()[0]
    assert entry.state == "done" and entry.summary
    assert entry.summary == "Pushed to YouTube Music: 2 playlists, 1 of 3 songs."
