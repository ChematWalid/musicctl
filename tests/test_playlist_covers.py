"""A picture that the user chose for a playlist: kept here, shown everywhere, and never sent to the source."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tarab.app import open_app
from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.models import PlaylistEntry
from tarab.core.playlist_covers import FILENAME, FOLDER
from tarab.events import _about_playlists
from tarab.ops import playlist_covers
from tests.phone.test_files import PNG as IN_THE_SONG
from tests.phone.test_files import api_of, ask, get, running, target, with_cover
from tests.test_covers import JPEG, PNG

SONG = "Alpha - One.mp3"

type Run = Callable[..., Any]


@pytest.fixture
def run(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command that has to end with `code`, and returns its data, or its error."""

    def command(*argv: str, code: int = 0) -> Any:
        capsys.readouterr()
        got = main(["-c", str(sandbox / "config.toml"), "--json", *argv])
        envelope = json.loads(capsys.readouterr().out)
        assert got == code, envelope
        return envelope["error"]["message"] if code else envelope["data"]

    return command


def fill(cfg: MusicConfig, name: str, *songs: str) -> None:
    """As a sync, a rule, the recommendations of the day and the user do."""
    entries = [PlaylistEntry(0, Path(song).stem, f"../Tracks/{song}") for song in songs]
    open_app(cfg).store.save(name, entries)


@pytest.fixture
def mix(cfg: MusicConfig) -> str:
    """A playlist with a song."""
    fill(cfg, "Mix", SONG)
    return "Mix"


@pytest.fixture
def picture(tmp_path: Path) -> str:
    file = tmp_path / "chosen.png"
    file.write_bytes(PNG)
    return str(file)


def cover_of(run: Run, name: str) -> str | None:
    [found] = [row["cover"] for row in run("list", "--playlists") if row["name"] == name]
    return found


def copies(cfg: MusicConfig) -> int:
    return len(list((cfg.state_dir / FOLDER).iterdir()))


def test_a_cover_is_chosen_replaced_and_cleared(cfg: MusicConfig, run: Run, mix: str, picture: str) -> None:
    """The original may vanish, and the first copy goes when nothing needs it."""
    assert cover_of(run, mix) is None
    [told] = run("playlist", "cover", mix, "--image", picture)
    Path(picture).unlink()
    first = cover_of(run, mix)
    assert first == told["cover"] and first and Path(first).read_bytes() == PNG
    other = Path(picture).with_suffix(".jpg")
    other.write_bytes(JPEG)
    run("playlist", "cover", mix, "--image", str(other))
    second = cover_of(run, mix)
    assert second and Path(second).read_bytes() == JPEG and copies(cfg) == 1
    run("playlist", "cover", mix, "--no-image")
    assert cover_of(run, mix) is None and copies(cfg) == 0
    [row] = run("list", "--playlists")
    assert row["front"] == [SONG]


def test_a_copy_that_is_gone_leaves_the_covers_of_the_songs(run: Run, mix: str, picture: str) -> None:
    [told] = run("playlist", "cover", mix, "--image", picture)
    Path(told["cover"]).unlink()
    assert cover_of(run, mix) is None


@pytest.mark.parametrize("data", [b"", b"<svg/>", b"GIF89a" + b"x" * 50, JPEG + b"x" * 2000])
def test_what_is_no_picture_or_too_large_changes_nothing(
    cfg: MusicConfig, run: Run, mix: str, picture: str, data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(playlist_covers, "MAX_IMAGE_BYTES", 1000)
    run("playlist", "cover", mix, "--image", picture)
    Path(picture).write_bytes(data)
    run("playlist", "cover", mix, "--image", picture, code=2)
    run("playlist", "cover", mix, "--image", "/nowhere.png", code=2)
    run("playlist", "cover", mix, code=2)
    run("playlist", "cover", "Nobody has this", "--no-image", code=2)
    run("--dry-run", "playlist", "cover", mix, "--no-image")
    assert cover_of(run, mix) is not None and copies(cfg) == 1


def test_a_cover_follows_a_rename_and_its_undo(run: Run, mix: str, picture: str) -> None:
    run("playlist", "cover", mix, "--image", picture)
    run("playlist", "rename", mix, "Road")
    assert cover_of(run, "Road")
    run("undo", "Road")
    assert cover_of(run, mix)


def test_a_cover_goes_with_its_playlist_and_comes_back(
    cfg: MusicConfig, run: Run, mix: str, picture: str
) -> None:
    """Also when another playlist got the picture and lost it meanwhile. A new one of that name has none."""
    run("playlist", "cover", mix, "--image", picture)
    run("playlist", "delete", mix)
    assert json.loads((cfg.state_dir / FILENAME).read_text()) == {}
    run("playlist", "create", "Other")
    run("playlist", "cover", "Other", "--image", picture)
    run("playlist", "cover", "Other", "--no-image")
    run("undo", mix)
    assert cover_of(run, mix)
    run("undo", mix)
    run("undo", mix)
    assert cover_of(run, mix), "deleted again and brought back again"
    run("playlist", "delete", mix)
    run("playlist", "create", mix)
    assert cover_of(run, mix) is None


def test_an_earlier_version_of_a_deleted_playlist_has_its_cover(
    cfg: MusicConfig, run: Run, mix: str, picture: str
) -> None:
    run("playlist", "cover", mix, "--image", picture)
    fill(cfg, mix)
    run("playlist", "delete", mix)
    version = run("undo", mix, "--list")["versions"][-1]["id"]
    run("undo", mix, "--to", version)
    assert cover_of(run, mix)


def test_undoing_a_change_of_the_songs_leaves_the_cover(
    cfg: MusicConfig, run: Run, mix: str, picture: str
) -> None:
    fill(cfg, mix, SONG, "Beta - Two.mp3")
    run("playlist", "cover", mix, "--image", picture)
    run("undo", mix)
    assert cover_of(run, mix)


def test_a_list_that_is_filled_anew_keeps_its_cover(cfg: MusicConfig, run: Run, picture: str) -> None:
    fill(cfg, "Followed", SONG)
    run("playlist", "cover", "Followed", "--image", picture)
    fill(cfg, "Followed", "Beta - Two.mp3")
    assert cover_of(run, "Followed")


def test_every_place_that_shows_playlists_has_the_cover(run: Run, mix: str, picture: str) -> None:
    run("playlist", "cover", mix, "--image", picture)
    cover = cover_of(run, mix)
    [group] = [it for it in run("search", "--group", mix) if it["kind"] == "playlists"]
    assert [row["cover"] for row in group["items"]] == [cover]
    [section] = [it for it in run("home")["sections"] if it["kind"] == "playlists"]
    assert [row["cover"] for row in section["items"]] == [cover]


def test_the_phone_gets_the_cover(cfg: MusicConfig, run: Run, picture: str) -> None:
    """Under an id of its own, as apps keep what they got. Without the file, the cover of the first song is sent."""
    song = with_cover(cfg)
    fill(cfg, "Mix", song)
    with_songs = ask(api_of(cfg), "getPlaylists")["playlists"]["playlist"][0]["coverArt"]
    Path(picture).write_bytes(JPEG)
    run("playlist", "cover", "Mix", "--image", picture)
    api = api_of(cfg)
    [listed] = ask(api, "getPlaylists")["playlists"]["playlist"]
    assert listed["coverArt"] != with_songs
    with running(api) as server:
        for ident in (listed["id"], listed["coverArt"]):
            response, body = get(server, target("getCoverArt", id=ident))
            assert (response.headers["Content-Type"], body) == ("image/jpeg", JPEG)
        Path(str(cover_of(run, "Mix"))).unlink()
        for ident in (listed["id"], listed["coverArt"]):
            assert get(server, target("getCoverArt", id=ident))[1] == IN_THE_SONG


def test_the_gui_is_told_of_a_new_cover(cfg: MusicConfig, run: Run, mix: str, picture: str) -> None:
    before = _about_playlists(cfg)
    run("playlist", "cover", mix, "--image", picture)
    assert _about_playlists(cfg) != before


@pytest.mark.parametrize("image", ["../../secret.png", "/etc/passwd", 3])
def test_a_damaged_list_is_neither_empty_nor_followed(
    cfg: MusicConfig, run: Run, mix: str, image: object
) -> None:
    (cfg.state_dir / FILENAME).write_text(json.dumps({mix: image}), encoding="utf-8")
    assert "is damaged" in run("playlist", "delete", mix, code=1)
    assert (cfg.playlists_dir / "Mix.m3u8").is_file()


def test_a_backup_has_the_covers(
    cfg: MusicConfig, run: Run, mix: str, picture: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    run("playlist", "cover", mix, "--image", picture)
    archive = tmp_path / "all.zip"
    with caplog.at_level(logging.WARNING):
        run("backup", "--output", str(archive))
    run("playlist", "cover", mix, "--no-image")
    assert copies(cfg) == 0
    run("restore", str(archive))
    cover = cover_of(run, mix)
    assert cover and Path(cover).read_bytes() == PNG and not caplog.records
