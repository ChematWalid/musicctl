"""`tag clean`, `tag cover`, `tag gain` on real audio files in every taggable format."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import mutagen
import pytest
from mutagen.easyid3 import EasyID3
from mutagen.flac import Picture
from mutagen.id3 import ID3, SYLT, TXXX, USLT

from musicctl.cli import main
from musicctl.core.cleaning import clean_song, strip_download_noise
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.fsutil import keep_added_time
from musicctl.errors import MusicctlError
from musicctl.sinks import http
from musicctl.smart.tags import TagCache, read_tags
from musicctl.tagging import releases
from musicctl.tagging.fill import TagReport, TagRun, fill, measure
from musicctl.tagging.musicbrainz import MusicBrainzGenres
from musicctl.tagging.releases import Song, choose_release
from tests.fakes import FakeServer

FFMPEG = shutil.which("ffmpeg")
"""Looked up before the fixture hides the PATH."""
CODECS = {"mp3": "libmp3lame", "flac": "flac", "opus": "libopus", "ogg": "libvorbis", "m4a": "aac"}
JPEG = b"\xff\xd8\xff\xe0" + b"fake jpeg" * 20
OLD = 1_600_000_000_000_000_000
"""A time of adding long ago, in ns."""

needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg is not installed")
every_format = pytest.mark.parametrize("ext", CODECS)


def tone(path: Path, volume: float = 1.0, seconds: int = 4) -> Path:
    """A 440 Hz tone in the format of `path`'s suffix, tagged like a YouTube download, added long ago."""
    source = f"sine=440:duration={seconds}:sample_rate=48000,volume={volume}"
    tags = ["-metadata", "artist=AlphaVEVO", "-metadata", "title=Alpha - Song (Official Video) [HD]"]
    tags += ["-metadata", "comment=keep me"]
    cmd = [str(FFMPEG), "-nostdin", "-v", "error", "-f", "lavfi", "-i", source, *tags]
    subprocess.run([*cmd, "-c:a", CODECS[path.suffix[1:]], str(path)], check=True)
    os.utime(path, ns=(OLD, OLD))
    return path


@pytest.fixture
def online(cfg: MusicConfig, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch) -> Any:
    """`(cfg, server)` with an empty library and MusicBrainz/Cover Art Archive served locally."""
    server, url = fake
    for old in cfg.tracks_dir.iterdir():
        old.unlink()
    path = cfg.path
    assert path is not None
    path.write_text(path.read_text() + f'\n[tagging]\nmusicbrainz_api = "{url}"\ncoverart_api = "{url}"\n')
    monkeypatch.setattr(MusicBrainzGenres, "min_interval", 0.0)
    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0.0)
    server.routes[("GET", "/recording")] = lambda _q: {"recordings": [recording()]}
    server.routes[("GET", "/release-group/rg-album/front-500")] = JPEG
    return load_config(path), server


def release(title: str, kind: str, date: str, *secondary: str, by: str = "") -> dict[str, Any]:
    return {
        "title": title,
        "status": "Official",
        "date": date,
        "artist-credit": [{"name": by}] if by else None,
        "release-group": {
            "id": f"rg-{title.lower()}",
            "primary-type": kind,
            "secondary-types": list(secondary) or None,
        },
    }


def recording(**changes: Any) -> dict[str, Any]:
    return {
        "score": 100,
        "title": "Song",
        "length": 4000,
        "disambiguation": None,
        "first-release-date": "2016-11-01",
        "artist-credit": [{"name": "Alpha"}],
        "releases": [
            release("Hits", "Album", "2010-01-01", "Compilation"),
            release("Various", "Album", "2011-01-01", by="Various Artists"),
            release("Song", "Single", "2016-11-01"),
            release("Deluxe", "Album", "2018-01-01"),
            release("Album", "Album", "2017-02-03"),
        ],
        **changes,
    }


def run(cfg: MusicConfig, what: str, *files: Path, **options: bool) -> TagReport:
    return fill(what, TagRun(cfg, list(files), **options))


def test_download_noise_goes_but_versions_and_credits_stay() -> None:
    for noisy in (
        "Song (Official Video)",
        "Song [Official Music Video] [HD]",
        "Song (Lyrics)",
        "Song (with lyrics)",
        "Song | Official Audio",
        "Song - Official Lyric Video",
        "Song (4K)",
    ):
        assert strip_download_noise(noisy) == "Song"
    for clean in (
        "Song (Official Remix)",
        "Song (Official Live Video)",
        "Song (Video Edit)",
        "Song (feat. Beta)",
        "Song - 2011 Remaster",
        "Song (Live)",
        "Song - Video",
        "(Lyrics)",
        "1989 (2014)",
        "أغنية (ريمكس)",
    ):
        assert strip_download_noise(clean) == clean
    assert clean_song("AlphaBetaVEVO", "Alpha Beta - Song (Audio)") == ("Alpha Beta", "Song")
    assert clean_song("Alpha - Topic", "Song - Remix") == ("Alpha", "Song - Remix")


def test_release_choice() -> None:
    song = Song("Alpha", "Song", 4)
    chosen = choose_release(song, [recording()])
    assert chosen is not None and (chosen.album, chosen.year, chosen.group) == ("Album", 2016, "rg-album")
    own = choose_release(Song("Alpha", "Song", 4, "Hits"), [recording()])
    assert own is not None and own.album == "Hits"
    for other in (
        recording(title="Song (live)"),
        recording(disambiguation="live, 2015-01-01"),
        recording(title="Songs"),
        recording(length=90_000),
        recording(score=50),
        recording(**{"artist-credit": [{"name": "Beta"}]}),
        recording(releases=[release("Hits", "Album", "2010", "Compilation")]),
        recording(releases=None),
    ):
        assert choose_release(song, [other]) is None
    live = recording(title="Song (live)", releases=[release("Tour", "Album", "2019", "Live")])
    assert choose_release(Song("Alpha", "Song (Live)", 4), [live]) is not None


def test_keep_added_time(tmp_path: Path) -> None:
    path = tmp_path / "x"
    path.write_text("a")
    os.utime(path, ns=(OLD, OLD))
    with keep_added_time(path):
        path.write_text("b")
    assert path.stat().st_mtime_ns == OLD + 1_000_000


@needs_ffmpeg
@every_format
def test_clean_fixes_names_and_fills_album_and_year(online: Any, ext: str) -> None:
    """The cache notices the change, although the file is not newly added."""
    cfg, server = online
    path = tone(cfg.tracks_dir / f"Alpha - Song.{ext}")
    cache = TagCache(cfg.state_dir)
    assert cache.get(path).title == "Alpha - Song (Official Video) [HD]"
    link = cfg.playlists_dir / "Mix" / path.name
    link.parent.mkdir()
    os.link(path, link)
    assert run(cfg, "clean", path, dry_run=True).tagged == 1
    assert path.stat().st_mtime_ns == OLD

    assert run(cfg, "clean", path).tagged == 1
    tags = cache.get(path)
    assert (tags.artist, tags.title, tags.album, tags.year) == ("Alpha", "Song", "Album", 2016)
    assert path.stat().st_mtime_ns == OLD + 1_000_000
    assert link.samefile(path) and path.name == f"Alpha - Song.{ext}"
    assert "keep me" in str(dict(mutagen.File(path).tags.items()))  # type: ignore[union-attr]
    asked = len(server.requests)
    assert run(cfg, "clean", path).nothing_to_do == 1
    assert len(server.requests) == asked
    assert server.requests[0][2]["query"] == ['recording:"Song" AND artist:"Alpha"']


@needs_ffmpeg
@every_format
def test_cover_is_embedded_once(online: Any, ext: str) -> None:
    cfg, server = online
    path = tone(cfg.tracks_dir / f"Alpha - Song.{ext}")
    assert run(cfg, "cover", path).tagged == 1
    audio = mutagen.File(path)
    assert audio is not None
    if ext == "mp3":
        image = audio.tags.getall("APIC")[0].data
    elif ext == "m4a":
        image = bytes(audio.tags["covr"][0])
    elif ext == "flac":
        image = audio.pictures[0].data
    else:
        image = Picture(base64.b64decode(audio.tags["metadata_block_picture"][0])).data  # type: ignore[no-untyped-call]
    assert image == JPEG
    assert read_tags(path).title == "Alpha - Song (Official Video) [HD]"
    assert path.stat().st_mtime_ns == OLD + 1_000_000
    asked = len(server.requests)
    assert run(cfg, "cover", path).nothing_to_do == 1 and len(server.requests) == asked


def test_mp3_lyrics_and_other_frames_survive(online: Any) -> None:
    """The old tag is replaced, not doubled."""
    cfg, _server = online
    path = cfg.tracks_dir / "Alpha - Song.mp3"
    path.write_bytes(b"")
    frames = ID3()  # type: ignore[no-untyped-call]
    frames.add(USLT(encoding=3, lang="XXX", desc="", text="[00:01.00]كلمات"))  # type: ignore[no-untyped-call]
    frames.add(SYLT(encoding=3, lang="XXX", format=2, type=1, desc="", text=[("la", 1000)]))  # type: ignore[no-untyped-call]
    frames.add(TXXX(encoding=3, desc="replaygain_album_gain", text=["-1 dB"]))  # type: ignore[no-untyped-call]
    frames.add(TXXX(encoding=3, desc="replaygain_track_gain", text=["-99 dB"]))  # type: ignore[no-untyped-call]
    frames.save(path)
    assert run(cfg, "clean", path).tagged == run(cfg, "cover", path).tagged == 1
    from musicctl.core.tag_writing import write_gain

    write_gain(path, -8.0, 0.5)
    after = ID3(path)  # type: ignore[no-untyped-call]
    assert after.getall("USLT")[0].text == "[00:01.00]كلمات"
    assert after.getall("SYLT")[0].text == [("la", 1000)]
    assert after["TXXX:replaygain_album_gain"].text == ["-1 dB"]
    assert "TXXX:replaygain_track_gain" not in after
    assert after["TXXX:REPLAYGAIN_TRACK_GAIN"].text == ["-10.00 dB"]
    assert after["TXXX:REPLAYGAIN_TRACK_PEAK"].text == ["0.500000"]


@pytest.mark.parametrize("what", ["clean", "cover"])
def test_unknown_songs_are_cached_but_failures_are_not(online: Any, what: str) -> None:
    """After a failure it is asked again. What is known to be unknown is not asked again."""
    cfg, server = online
    path = cfg.tracks_dir / "Alpha - Song.mp3"
    path.write_bytes(b"")
    EasyID3().save(path)  # type: ignore[no-untyped-call]
    server.routes[("GET", "/recording")] = lambda _q: {"__status__": 503}
    assert run(cfg, what, path).failed == 1
    server.routes[("GET", "/recording")] = lambda _q: {"recordings": []}
    assert run(cfg, what, path).not_found == 1
    asked = len(server.requests)
    assert run(cfg, what, path).not_found == 1
    assert len(server.requests) == asked


def test_missing_art_is_a_miss_and_a_broken_archive_is_not(online: Any) -> None:
    cfg, server = online
    path = cfg.tracks_dir / "Alpha - Song.mp3"
    path.write_bytes(b"")
    art = ("GET", "/release-group/rg-album/front-500")
    server.routes[art] = lambda _q: {"__status__": 500}
    assert run(cfg, "cover", path).failed == 1
    server.routes[art] = b"<html>not an image</html>"
    assert run(cfg, "cover", path).failed == 1
    server.routes[art] = lambda _q: {"__status__": 404}
    assert run(cfg, "cover", path).not_found == 1
    assert list(json.loads((cfg.state_dir / "cover_misses.json").read_text())) == ["alpha - song"]


def test_lookups_stop_when_musicbrainz_stays_unreachable(online: Any) -> None:
    cfg, server = online
    server.routes[("GET", "/recording")] = lambda _q: {"__status__": 500}
    files = [cfg.tracks_dir / f"Alpha - Song {i}.mp3" for i in range(releases.GIVE_UP_AFTER + 3)]
    for path in files:
        path.write_bytes(b"")
    assert run(cfg, "clean", *files).failed == len(files)
    assert len(server.requests) == releases.GIVE_UP_AFTER


@needs_ffmpeg
@every_format
def test_gain_matches_ffmpegs_own_summary(
    online: Any, ext: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg, _server = online
    path = tone(cfg.tracks_dir / f"Alpha - Song.{ext}", volume=4)
    monkeypatch.setenv("PATH", str(Path(str(FFMPEG)).parent))
    args = [str(FFMPEG), "-hide_banner", "-i", str(path), "-af", "ebur128=peak=sample", "-f", "null", "-"]
    summary = subprocess.run(args, capture_output=True, text=True, check=True).stderr.split("Summary:")[1]
    loudness, peak_db = (float(re.findall(rf"{k}:\s+(-?[\d.]+)", summary)[0]) for k in ("I", "Peak"))

    assert main(["-c", str(cfg.path), "library | tag gain", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["actions"][0]["tagged"] == 1
    tags = mutagen.File(path).tags  # type: ignore[union-attr]
    if ext == "opus":
        assert int(tags["R128_TRACK_GAIN"][0]) == round((-23 - loudness) * 256)
        assert "REPLAYGAIN_TRACK_GAIN" not in tags
    else:
        prefix = {"mp3": "TXXX:", "m4a": "----:com.apple.iTunes:"}.get(ext, "")
        gain, peak = (
            tags[prefix + (name.lower() if ext == "m4a" else name)][0]
            for name in ("REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK")
        )
        gain, peak = (v.decode() if isinstance(v, bytes) else str(v) for v in (gain, peak))
        assert gain == f"{-18 - loudness:.2f} dB"
        assert float(peak) == pytest.approx(10 ** (peak_db / 20), abs=0.006)
    assert read_tags(path).title == "Alpha - Song (Official Video) [HD]"
    assert path.stat().st_mtime_ns == OLD + 1_000_000
    assert run(cfg, "gain", path).nothing_to_do == 1
    assert run(cfg, "gain", path, overwrite=True).tagged == 1
    assert len([k for k in mutagen.File(path).tags.keys() if "track_gain" in k.lower()]) == 1  # type: ignore[union-attr] # noqa: SIM118


@needs_ffmpeg
def test_silence_and_broken_files_get_no_gain(online: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg, _server = online
    monkeypatch.setenv("PATH", str(Path(str(FFMPEG)).parent))
    silent = tone(cfg.tracks_dir / "Silent.flac", volume=0)
    broken = cfg.tracks_dir / "Broken.mp3"
    broken.write_bytes(b"not audio")
    report = run(cfg, "gain", silent, broken)
    assert (report.tagged, report.not_found, report.failed) == (0, 1, 1)
    with pytest.raises(MusicctlError, match="could not measure"):
        measure(str(FFMPEG), broken)


def test_options_of_other_tags_are_rejected(cfg: MusicConfig) -> None:
    for args in (["cover", "--overwrite"], ["gain", "--max", "3"], ["clean", "--source", "lastfm"]):
        assert main(["-c", str(cfg.path), "tag", *args]) == 2
