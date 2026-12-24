"""`[sinks.device] transcode`: converted copies are complete, current, tagged and never touch the library."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import mutagen
import pytest
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TCON, TIT2, TPE1, USLT

from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.lock import library_lock
from musicctl.sinks.base import SINKS
from musicctl.smart.tags import read_tags
from musicctl.transcode import parse_profile
from tests.conftest import executable

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="needs ffmpeg")
PNG = b"\x89PNG\r\n\x1a\n-cover"


def tone(path: Path, *codec: str) -> Path:
    """A two-second sine with tags."""
    source = ["-f", "lavfi", "-i", "sine=duration=2", "-metadata", "title=One", "-metadata", "artist=Alpha"]
    subprocess.run([str(FFMPEG), "-v", "error", "-y", *source, *codec, str(path)], check=True)
    return path


@pytest.fixture
def ffmpeg_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Real ffmpeg on PATH behind a wrapper that logs one line per run."""
    bindir, log = tmp_path / "bin", tmp_path / "ffmpeg.log"
    bindir.mkdir()
    log.touch()
    (bindir / "ffmpeg").write_text(f'#!/bin/sh\necho run >> "{log}"\nexec "{FFMPEG}" "$@"\n')
    executable(bindir / "ffmpeg")
    monkeypatch.setenv("PATH", str(bindir))
    return log


def runs(log: Path) -> int:
    return len(log.read_text().splitlines())


def setup(sandbox: Path, profile: str, *files: str) -> MusicConfig:
    """Config with the device sink and a library playlist `Mix` of `files`."""
    path = sandbox / "config.toml"
    base = path.read_text().split("\n[sinks.device]")[0]
    transcode = f'transcode = "{profile}"\n' if profile else ""
    path.write_text(
        f'{base}\n[sinks.device]\nenabled = true\ndir = "{(sandbox / "phone").as_posix()}"\n{transcode}'
    )
    lines = "".join(f"#EXTINF:2,{Path(f).stem}\n../Tracks/{f}\n" for f in files)
    (sandbox / "Playlists" / "Mix.m3u8").write_text("#EXTM3U\n" + lines)
    return load_config(path)


def push(cfg: MusicConfig) -> bool:
    from musicctl.core.store import PlaylistStore

    sink = SINKS.get("device")
    sink.export(cfg, "Mix", PlaylistStore(cfg).load("Mix"), dry_run=False)
    return sink.refresh(cfg, ["Mix"], dry_run=False)


def on_device(sandbox: Path) -> list[str]:
    return sorted(p.name for p in (sandbox / "phone" / "Tracks").iterdir())


def playlist(sandbox: Path) -> list[str]:
    lines = (sandbox / "phone" / "Mix.m3u8").read_text().splitlines()
    return [line for line in lines if not line.startswith("#")]


def test_mp3_becomes_opus_with_tags_cover_and_lyrics(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.mp3", "-b:a", "320k")
    tags = ID3(src)
    tags.add(TCON(encoding=3, text=["Pop", "Soul"]))
    tags.add(USLT(encoding=3, lang="eng", desc="", text="[00:01.00]hi"))
    tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=PNG))
    tags.save(src)
    before = src.read_bytes()
    cfg = setup(sandbox, "opus 96k", src.name)
    assert push(cfg)
    assert on_device(sandbox) == ["A - B.opus"] and playlist(sandbox) == ["Tracks/A - B.opus"]
    out = mutagen.File(sandbox / "phone" / "Tracks" / "A - B.opus")
    assert type(out).__name__ == "OggOpus" and out.info.length == pytest.approx(2, abs=0.1)
    assert out["title"] == ["One"] and out["genre"] == ["Pop", "Soul"] and out["lyrics"] == ["[00:01.00]hi"]
    assert read_tags(sandbox / "phone" / "Tracks" / "A - B.opus").cover
    assert src.read_bytes() == before


def test_mp3_to_smaller_mp3_keeps_id3_and_does_not_write_through_the_hardlink(
    sandbox: Path, ffmpeg_log: Path
) -> None:
    """
    Without `transcode`, the file on the device is a hardlink to the original. Back to originals, the
    small copy must not stay.
    """
    src = tone(sandbox / "Tracks" / "A - B.mp3", "-b:a", "320k")
    tags = ID3(src)
    tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=PNG))
    tags.save(src)
    before = src.read_bytes()
    push(setup(sandbox, "", src.name))
    dest = sandbox / "phone" / "Tracks" / "A - B.mp3"
    assert dest.samefile(src)
    assert push(setup(sandbox, "mp3 128k", src.name))
    assert src.read_bytes() == before and read_tags(dest).bitrate == 128
    assert ID3(dest).getall("APIC")[0].data == PNG
    push(setup(sandbox, "", src.name))
    assert dest.samefile(src)


def test_flac_cover_reaches_mp3(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.flac")
    flac = FLAC(src)
    picture = Picture()
    picture.data, picture.mime, picture.type = PNG, "image/png", 3
    flac.add_picture(picture)
    flac["genre"] = ["Pop", "Soul"]
    flac.save()
    assert push(setup(sandbox, "mp3 192k", src.name))
    id3 = ID3(sandbox / "phone" / "Tracks" / "A - B.mp3")
    assert id3.getall("APIC")[0].data == PNG and str(id3["TPE1"]) == "Alpha"


def test_only_changes_are_converted_again(sandbox: Path, ffmpeg_log: Path) -> None:
    """The file is damaged on the device."""
    src = tone(sandbox / "Tracks" / "A - B.mp3", "-b:a", "320k")
    cfg = setup(sandbox, "opus 96k", src.name)
    assert push(cfg) and push(cfg) and runs(ffmpeg_log) == 1
    tags = ID3(src)
    tags["TIT2"] = TIT2(encoding=3, text="New")
    tags.save(src)
    assert push(cfg) and runs(ffmpeg_log) == 2
    assert push(setup(sandbox, "opus 64k", src.name)) and runs(ffmpeg_log) == 3
    (sandbox / "phone" / "Tracks" / "A - B.opus").write_bytes(b"cut")
    assert push(setup(sandbox, "opus 64k", src.name)) and runs(ffmpeg_log) == 4


def test_source_already_small_enough_is_linked(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.mp3", "-b:a", "128k")
    assert push(setup(sandbox, "mp3 192k", src.name)) and runs(ffmpeg_log) == 0
    assert (sandbox / "phone" / "Tracks" / src.name).samefile(src)


def test_same_stem_gets_distinct_names(sandbox: Path, ffmpeg_log: Path) -> None:
    tone(sandbox / "Tracks" / "A - B.mp3")
    tone(sandbox / "Tracks" / "A - B.flac")
    assert push(setup(sandbox, "opus 96k", "A - B.mp3", "A - B.flac"))
    assert on_device(sandbox) == ["A - B (flac).opus", "A - B (mp3).opus"]
    assert playlist(sandbox) == ["Tracks/A - B (mp3).opus", "Tracks/A - B (flac).opus"]


def test_failed_conversion_leaves_no_file_and_keeps_the_old_one(
    sandbox: Path, ffmpeg_log: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """
    It writes half a file, then dies like an interrupted ffmpeg. Old audio is not pruned. "Alpha - One" is
    no real audio.
    """
    good = tone(sandbox / "Tracks" / "A - B.mp3")
    push(setup(sandbox, "", good.name, "Alpha - One.mp3"))
    ffmpeg = sandbox / "bin" / "ffmpeg"
    real = ffmpeg.read_text()
    ffmpeg.write_text('#!/bin/sh\nfor last; do :; done\nprintf OggS > "$last"\nexit 255\n')
    cfg = setup(sandbox, "opus 96k", good.name, "Alpha - One.mp3")
    assert not push(cfg)
    assert on_device(sandbox) == ["A - B.mp3", "Alpha - One.mp3"]
    ffmpeg.write_text(real)
    assert not push(cfg)
    assert on_device(sandbox) == ["A - B.opus", "Alpha - One.mp3"]
    assert "Not converted for the device: Alpha - One.mp3" in caplog.text


def test_missing_ffmpeg_is_reported(
    sandbox: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    tone(sandbox / "Tracks" / "A - B.mp3")
    assert not push(setup(sandbox, "opus 96k", "A - B.mp3"))
    assert "needs ffmpeg" in caplog.text
    assert main(["-c", str(sandbox / "config.toml"), "doctor", "--only", "binaries"]) == 1
    assert "sink 'device' is enabled but ffmpeg is not installed" in capsys.readouterr().out


def test_edits_write_the_playlist_before_converting(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.mp3")
    setup(sandbox, "opus 96k")
    config = ["-c", str(sandbox / "config.toml")]
    assert main([*config, "add", str(src), "-p", "Mix", "--no-refresh"]) == 0
    assert playlist(sandbox) == ["Tracks/A - B.opus"] and runs(ffmpeg_log) == 0
    assert main([*config, "refresh"]) == 0
    assert on_device(sandbox) == ["A - B.opus"] and runs(ffmpeg_log) == 1


def test_leftovers_are_removed_and_a_second_run_does_not_interfere(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.mp3")
    cfg = setup(sandbox, "opus 96k", src.name)
    leftover = sandbox / "phone" / "Tracks" / ".syncthing.musicctl-x.tmp"
    leftover.parent.mkdir(parents=True)
    leftover.touch()
    with library_lock(cfg.state_dir / "device"):
        assert not push(cfg)
    assert leftover.exists() and push(cfg) and on_device(sandbox) == ["A - B.opus"]


def test_the_library_itself_is_never_converted_or_pruned(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.mp3")
    setup(sandbox, "opus 96k", src.name)
    path = sandbox / "config.toml"
    path.write_text(path.read_text().replace((sandbox / "phone").as_posix(), sandbox.as_posix()))
    before = sorted(os.listdir(sandbox / "Tracks"))
    assert not push(load_config(path))
    assert sorted(os.listdir(sandbox / "Tracks")) == before and runs(ffmpeg_log) == 0


@pytest.mark.parametrize("raw", ["aac 128k", "opus", "mp3 999k", "opus 1k"])
def test_bad_profiles_are_rejected(raw: str) -> None:
    with pytest.raises(ValueError, match="Invalid transcode profile"):
        parse_profile(raw)


def test_opus_tags_reach_mp3(sandbox: Path, ffmpeg_log: Path) -> None:
    src = tone(sandbox / "Tracks" / "A - B.opus", "-c:a", "libopus")
    assert push(setup(sandbox, "mp3 192k", src.name))
    assert ID3(sandbox / "phone" / "Tracks" / "A - B.mp3")["TPE1"] == TPE1(encoding=3, text="Alpha")
