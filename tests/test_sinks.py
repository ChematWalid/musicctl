"""File-based sinks write what each player expects."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import PlaylistEntry
from musicctl.sinks.audacious import playlist_id
from musicctl.sinks.base import SINKS
from musicctl.sinks.cliamp import CliampSink
from tests.conftest import executable, on_linux


def entries(cfg: MusicConfig) -> list[PlaylistEntry]:
    return [
        PlaylistEntry(61, "Alpha - One", "../Tracks/Alpha - One.mp3"),
        PlaylistEntry(0, "Beta - Two", "../Tracks/Beta - Two.mp3"),
    ]


def config_with(sandbox: Path, extra: str) -> MusicConfig:
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + extra, encoding="utf-8")
    return load_config(path)


def test_cmus_writes_absolute_paths(sandbox: Path) -> None:
    cfg = config_with(sandbox, f'\n[sinks.cmus]\nenabled = true\ndir = "{sandbox.as_posix()}/cmus"\n')
    SINKS.get("cmus").export(cfg, "Mix", entries(cfg), dry_run=False)
    assert (sandbox / "cmus" / "Mix").read_text().splitlines() == [
        str(sandbox / "Tracks" / "Alpha - One.mp3"),
        str(sandbox / "Tracks" / "Beta - Two.mp3"),
    ]


def test_audacious_writes_audpl_and_order(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    aud = sandbox / "aud"
    aud.mkdir()
    (aud / "order").write_text("1000\n")
    cfg = config_with(sandbox, f'\n[sinks.audacious]\nenabled = true\ndir = "{aud.as_posix()}"\n')
    sink = SINKS.get("audacious")
    sink.export(cfg, "My Mix", entries(cfg), dry_run=False)
    pid = playlist_id("My Mix")
    text = (aud / f"{pid}.audpl").read_text().splitlines()
    assert text[0] == "title=My%20Mix"
    assert text[1] == "uri=" + (sandbox / "Tracks" / "Alpha - One.mp3").as_uri()
    assert "length=61000" in text
    assert (aud / "order").read_text().split() == ["1000", str(pid)]
    sink.remove(cfg, "My Mix", dry_run=False)
    assert (aud / "order").read_text().split() == ["1000"]


def test_folder_sink_writes_chosen_format(sandbox: Path) -> None:
    cfg = config_with(
        sandbox, f'\n[sinks.folder]\nenabled = true\ndir = "{sandbox.as_posix()}/vlc"\nformat = "xspf"\n'
    )
    SINKS.get("folder").export(cfg, "Mix", entries(cfg), dry_run=False)
    text = (sandbox / "vlc" / "Mix.xspf").read_text()
    assert "<title>Mix</title>" in text and "Alpha%20-%20One.mp3" in text


def test_device_copies_audio_and_prunes_unreferenced(sandbox: Path) -> None:
    """The playlist is not among those of the sink."""
    device = sandbox / "phone"
    cfg = config_with(
        sandbox, f'\n[sinks.device]\nenabled = true\ndir = "{device.as_posix()}"\nplaylists = ["Mix"]\n'
    )
    sink = SINKS.get("device")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    sink.export(cfg, "Other", entries(cfg), dry_run=False)
    assert sorted(p.name for p in (device / "Tracks").iterdir()) == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert (device / "Mix.m3u8").read_text().splitlines()[-1] == "Tracks/Beta - Two.mp3"
    assert not (device / "Other.m3u8").exists()
    sink.export(cfg, "Mix", entries(cfg)[:1], dry_run=False)
    assert sink.refresh(cfg, ["Mix"], dry_run=False)
    assert [p.name for p in (device / "Tracks").iterdir()] == ["Alpha - One.mp3"]


def with_device(sandbox: Path) -> tuple[MusicConfig, Path]:
    device = sandbox / "phone"
    text = f'\n[sinks.device]\nenabled = true\ndir = "{device.as_posix()}"\n'
    return config_with(sandbox, text), device / "Tracks"


def on_device(tracks: Path) -> list[str]:
    return sorted(file.name for file in tracks.iterdir())


def test_songs_that_were_on_the_device_before_stay(sandbox: Path) -> None:
    """A stick with a library of its own, or a folder that the phone puts songs into."""
    cfg, tracks = with_device(sandbox)
    tracks.mkdir(parents=True)
    (tracks / "Only here.mp3").write_bytes(b"mine")
    (tracks / "Gamma - Three.mp3").write_bytes(b"another recording of a song in the library")
    sink = SINKS.get("device")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    assert sink.refresh(cfg, ["Mix"], dry_run=False)
    sink.export(cfg, "Mix", [], dry_run=False)
    assert sink.refresh(cfg, ["Mix"], dry_run=False)
    assert on_device(tracks) == ["Gamma - Three.mp3", "Only here.mp3"]


def test_a_device_folder_of_an_older_musicctl_is_still_tidied(sandbox: Path) -> None:
    """It did not write down what it put there: that is what the library has too."""
    cfg, tracks = with_device(sandbox)
    tracks.mkdir(parents=True)
    shutil.copy(cfg.tracks_dir / "Gamma - Three.mp3", tracks)
    sink = SINKS.get("device")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    assert sink.refresh(cfg, ["Mix"], dry_run=False)
    assert on_device(tracks) == ["Alpha - One.mp3", "Beta - Two.mp3"]


def test_a_song_that_left_the_library_leaves_the_device_too(sandbox: Path) -> None:
    cfg, tracks = with_device(sandbox)
    sink = SINKS.get("device")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    (cfg.tracks_dir / "Beta - Two.mp3").unlink()
    sink.export(cfg, "Mix", entries(cfg)[:1], dry_run=False)
    assert sink.refresh(cfg, ["Mix"], dry_run=False)
    assert on_device(tracks) == ["Alpha - One.mp3"]


@pytest.mark.parametrize("known", [True, False], ids=["noted", "linked by an older musicctl"])
def test_a_song_with_new_tags_goes_to_the_device_again(sandbox: Path, known: bool) -> None:
    """`tag edit` puts another file in the place of the song, so a hard link on the device keeps the old tags."""
    cfg, tracks = with_device(sandbox)
    sink = SINKS.get("device")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    if not known:
        (cfg.state_dir / "device" / "copied.json").unlink()
        sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    new = cfg.tracks_dir / "new"
    new.write_bytes(b"with other tags")
    new.replace(cfg.tracks_dir / "Beta - Two.mp3")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    assert (tracks / "Beta - Two.mp3").read_bytes() == b"with other tags"


def test_a_better_recording_on_the_device_is_not_replaced(sandbox: Path) -> None:
    cfg, tracks = with_device(sandbox)
    tracks.mkdir(parents=True)
    (tracks / "Beta - Two.mp3").write_bytes(b"mine")
    SINKS.get("device").export(cfg, "Mix", entries(cfg), dry_run=False)
    assert (tracks / "Beta - Two.mp3").read_bytes() == b"mine"


def test_a_file_that_took_the_place_of_ours_on_the_device_stays(sandbox: Path) -> None:
    cfg, tracks = with_device(sandbox)
    sink = SINKS.get("device")
    sink.export(cfg, "Mix", entries(cfg), dry_run=False)
    (tracks / "Beta - Two.mp3").unlink()
    (tracks / "Beta - Two.mp3").write_bytes(b"a better recording, from the phone")
    sink.export(cfg, "Mix", entries(cfg)[:1], dry_run=False)
    assert sink.refresh(cfg, ["Mix"], dry_run=False)
    assert on_device(tracks) == ["Alpha - One.mp3", "Beta - Two.mp3"]


def test_termusic_reports_whether_library_is_visible(sandbox: Path) -> None:
    conf = sandbox / "termusic.toml"
    cfg = config_with(sandbox, f'\n[sinks.termusic]\nenabled = true\nconfig = "{conf.as_posix()}"\n')
    conf.write_text('music_dirs = ["/somewhere/else"]\n')
    assert SINKS.get("termusic").refresh(cfg, [], dry_run=False) is False
    conf.write_text(f'music_dirs = ["{sandbox.as_posix()}"]\n')
    assert SINKS.get("termusic").refresh(cfg, [], dry_run=False) is True


def test_players_list_and_sync_command(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config_with(sandbox, f'\n[sinks.cmus]\nenabled = true\ndir = "{sandbox.as_posix()}/cmus"\n')
    cfg_arg = ["-c", str(sandbox / "config.toml")]
    main([*cfg_arg, "add", str(sandbox / "Tracks" / "Alpha - One.mp3"), "-p", "Mix", "--no-refresh"])
    (sandbox / "cmus" / "Mix").unlink()
    capsys.readouterr()
    assert main([*cfg_arg, "players", "--json"]) == 0
    assert "cmus" in capsys.readouterr().out
    assert main([*cfg_arg, "players", "sync", "--only", "cmus"]) == 0
    assert (sandbox / "cmus" / "Mix").is_file()
    assert open_app(load_config(sandbox / "config.toml")).sinks


def test_audacious_counts_as_closed_without_pgrep(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(sandbox))
    cfg = config_with(
        sandbox, f'\n[sinks.audacious]\nenabled = true\ndir = "{(sandbox / "aud").as_posix()}"\n'
    )
    assert SINKS.get("audacious").refresh(cfg, ["Liked"], dry_run=False) is True


@on_linux("a script stands in for cliamp")
def test_cliamp_takes_a_name_that_begins_like_an_option(
    sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = sandbox / "asked.txt"
    script = sandbox / "bin" / "cliamp"
    script.parent.mkdir()
    script.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n', encoding="utf-8")
    executable(script)
    monkeypatch.setenv("PATH", f"{script.parent}:/usr/bin:/bin")
    open_app(cfg).store.save("-Mix", [])
    CliampSink().refresh(cfg, ["-Mix"], dry_run=False)
    CliampSink().remove(cfg, "-Mix", dry_run=False)
    asked = [line for line in log.read_text(encoding="utf-8").splitlines() if "delete" in line]
    assert asked == ["playlist delete -- -Mix"] * 2
