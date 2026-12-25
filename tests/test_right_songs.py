"""A filter, a search, an import or a count is about the songs that were meant, however their names are written."""

from __future__ import annotations

import json
import os
import sys
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mutagen.id3 import ID3, TCON, TIT2, TPE1

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import TrackResult
from musicctl.core.naming import normalize_key
from musicctl.download.local import is_track
from musicctl.history.base import Play
from musicctl.history.stats import played_files
from musicctl.inputs.batch import load_batch_file

type Songs = Callable[..., list[str]]


def add(cfg: MusicConfig, name: str, artist: str = "", title: str = "", genres: tuple[str, ...] = ()) -> Path:
    path = cfg.tracks_dir / f"{name}.mp3"
    path.unlink(missing_ok=True)
    tags = ID3()
    tags.add(TPE1(encoding=3, text=artist or name.partition(" - ")[0]))
    tags.add(TIT2(encoding=3, text=title or name.partition(" - ")[2]))
    tags.add(TCON(encoding=3, text=list(genres)))
    tags.save(path)
    return path


@pytest.fixture
def files(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Songs:
    """Runs a command; returns the stems of the songs it lists."""

    def call(*args: str) -> list[str]:
        capsys.readouterr()
        main(["-c", str(sandbox / "config.toml"), "--json", *args])
        data = json.loads(capsys.readouterr().out)["data"]
        return [Path(row["file"]).stem for row in data if "file" in row] if isinstance(data, list) else []

    return call


def fill(cfg: MusicConfig, playlist: str, *names: str) -> None:
    store = open_app(cfg).store
    paths = [cfg.tracks_dir / f"{name}.mp3" for name in names]
    store.save(playlist, [store.entry_for(TrackResult(path, path.stem, 100)) for path in paths])


def test_a_song_in_several_playlists_is_in_each_of_them(cfg: MusicConfig, files: Songs) -> None:
    fill(cfg, "Gym", "Alpha - One", "Beta - Two")
    fill(cfg, "Liked", "Alpha - One")
    assert files("list", "--where", "playlist=Gym") == ["Alpha - One", "Beta - Two"]
    assert files("list", "--where", "playlist~'^Gym$'") == ["Alpha - One", "Beta - Two"]
    assert files("list", "--where", "playlist!=Liked") == ["Beta - Two", "Delta - Four", "Gamma - Three"]
    assert files("list", "--where", 'playlist=""') == ["Delta - Four", "Gamma - Three"]


def test_every_genre_of_a_song_counts(cfg: MusicConfig, files: Songs) -> None:
    add(cfg, "Alpha - One", genres=("Pop", "Soul"))
    for where in ("genre:soul", "genre=soul", "genre=pop", "soul"):
        assert files("list", "--where", where) == ["Alpha - One"]


def test_a_bare_word_is_looked_for_in_the_tags(cfg: MusicConfig, files: Songs) -> None:
    add(cfg, "AC_DC - Whats Up_", "AC/DC", "What's Up?")
    assert files("list", "--where", '"AC/DC"') == ["AC_DC - Whats Up_"]
    assert files("list", "--where", '"What\'s Up?"') == ["AC_DC - Whats Up_"]


def test_the_artist_of_a_rule_is_no_title(sandbox: Path, cfg: MusicConfig, files: Songs) -> None:
    add(cfg, "ABBA - Dancing Queen")
    add(cfg, "Queen - Rhapsody")
    with (sandbox / "config.toml").open("a", encoding="utf-8") as config:
        config.write('\n[smart."Royal"]\nartist = ["queen"]\n')
    files("smart", "refresh", "--no-refresh")
    assert files("list", "Royal") == ["Queen - Rhapsody"]


def test_a_part_of_a_playlist_is_found_without_accents(cfg: MusicConfig, files: Songs) -> None:
    add(cfg, "Beyoncé - Halo")
    fill(cfg, "Mix", "Beyoncé - Halo", "Alpha - One")
    files("slice", "Mix", "Out", "--artist", "beyonce", "--no-refresh")
    assert files("list", "Out") == ["Beyoncé - Halo"]
    files("slice", "Mix", "Out", "--match", "beyonce", "--no-refresh")
    assert files("list", "Out") == ["Beyoncé - Halo"]


def test_a_name_with_signs_that_fits_exactly_is_the_first(cfg: MusicConfig) -> None:
    from musicctl.services.finding import find_all, find_songs

    add(cfg, "Jay-Z - Problems")
    add(cfg, "Jay Zed - Song")
    add(cfg, "Jay Zed - Other")
    add(cfg, "Long - What's Up, What's Up Again", title="What's Up, What's Up Again")
    add(cfg, "Short - Whats Up_", title="What's Up?")
    ctx = open_app(cfg).context()
    [artists] = [group for group in find_all(ctx, "jay-z", 5).found if group.kind == "artists"]
    assert [it.name for it in artists.items if not hasattr(it, "song")] == ["Jay-Z", "Jay Zed"]
    assert find_songs(ctx, "What's Up?", 5).found.hits[0].song.title == "What's Up?"


@pytest.mark.parametrize("words", ["恋", "歌", "初恋", "恋の歌", "玄師 恋"])
def test_japanese_is_found_from_any_character(cfg: MusicConfig, files: Songs, words: str) -> None:
    add(cfg, "米津玄師 - 初恋の歌")
    assert files("search", words) == ["米津玄師 - 初恋の歌"]
    assert files("search", "歌の恋") == []


def test_plays_of_titles_without_letters_are_not_mixed_up(tmp_path: Path) -> None:
    names = ["Cold - ❤️.mp3", "Cold - ♾️.mp3"]
    for name in names:
        (tmp_path / name).touch()
    plays = [Play(datetime.now(UTC), "Cold", title) for title in ("❤️", "♾️", "🪐")]
    assert played_files(plays, tmp_path) == [*names, None]


def test_an_accent_that_is_a_character_of_its_own_changes_nothing() -> None:
    assert normalize_key(unicodedata.normalize("NFD", "Beyoncé")) == normalize_key("Beyoncé") == "beyoncé"


def test_numbered_songs_are_different_songs() -> None:
    assert not is_track("A - Interlude (1)", "A", "Interlude (2)")
    assert is_track("A - Interlude (1)", "A", "Interlude (1)")
    assert is_track("A - Song (1999)", "A", "Song")


def test_a_table_with_semicolons_is_read(cfg: MusicConfig, tmp_path: Path, files: Songs) -> None:
    table = tmp_path / "s.csv"
    table.write_text("title;artist\nTwo;Beta\n", encoding="utf-8")
    files("import", str(table), "--no-download", "-p", "New", "--no-refresh")
    assert files("list", "New") == ["Beta - Two"]
    assert [(item.title, item.artist) for item in load_batch_file(table)] == [("Two", "Beta")]


def test_a_file_without_songs_does_not_empty_a_playlist(
    cfg: MusicConfig, tmp_path: Path, files: Songs
) -> None:
    fill(cfg, "Mix", "Alpha - One")
    table = tmp_path / "odd.csv"
    table.write_text("what|who\nTwo|Beta\n", encoding="utf-8")
    files("import", str(table), "--no-download", "-p", "Mix", "--replace", "--no-refresh")
    assert files("list", "Mix") == ["Alpha - One"]


DEEP = "[" * 100_000


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.jspf", "[]"),
        ("a.jspf", '{"playlist": null}'),
        ("a.jspf", DEEP),
        ("a.jspf", "{"),
        ("a.csv", f"title\n{'x' * 200_000}\n"),
        ("a.json", '{"tracks": 5}'),
        ("a.json", DEEP),
        ("a.json", "{"),
    ],
)
def test_a_damaged_list_is_told_with_its_name(
    sandbox: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, text: str
) -> None:
    (tmp_path / name).write_text(text, encoding="utf-8")
    command = "batch" if name.endswith("json") else "import"
    assert main(["-c", str(sandbox / "config.toml"), command, str(tmp_path / name), "-p", "Mix"]) == 2
    assert f"{name} is damaged" in capsys.readouterr().err


@pytest.mark.parametrize("odd", ["~nobody1/x.mp3", f"{'x' * 300}.mp3", "a\0b.mp3"])
def test_an_odd_place_in_a_playlist_stops_no_other_song(tmp_path: Path, files: Songs, odd: str) -> None:
    (tmp_path / "Tape.m3u").write_text(f"#EXTM3U\n{odd}\nBeta - Two.mp3\n", encoding="utf-8")
    files("import", str(tmp_path / "Tape.m3u"), "--no-download", "--no-refresh")
    assert files("list", "Tape") == ["Beta - Two"]


@pytest.mark.skipif(sys.platform != "linux", reason="names are always text there")
def test_a_name_with_damaged_characters_hides_no_other_song(
    sandbox: Path, cfg: MusicConfig, files: Songs, capsys: pytest.CaptureFixture[str]
) -> None:
    (cfg.tracks_dir / os.fsdecode(b"Bj\xf6rk - Joga.mp3")).write_bytes(b"ID3")
    assert files("search", "alpha") == ["Alpha - One"]
    main(["-c", str(sandbox / "config.toml"), "search", "alpha"])
    assert "rk - Joga.mp3" in capsys.readouterr().err


@pytest.mark.parametrize(
    "link",
    [
        "https://www.youtube.com/playlist?list=PL1",
        "https://www.youtube.com/@somebody",
        "https://open.spotify.com/playlist/1",
        "https://open.spotify.com/intl-de/artist/1",
    ],
)
def test_a_link_with_many_songs_is_refused_before_the_download(
    sandbox: Path, capsys: pytest.CaptureFixture[str], link: str
) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "add", link, "-p", "Mix"]) == 2
    assert "many songs" in capsys.readouterr().err


def test_the_file_that_a_playlist_names_is_not_the_song_of_another_artist(
    sandbox: Path, tmp_path: Path, files: Songs
) -> None:
    cfg = load_config(sandbox / "config.toml")
    add(cfg, "Others - Intro")
    album = tmp_path / "album"
    album.mkdir()
    (album / "Intro.mp3").write_bytes(b"ID3 mine")
    (album / "Tape.m3u").write_text("#EXTM3U\n#EXTINF:95,Intro\nIntro.mp3\n", encoding="utf-8")
    files("import", str(album / "Tape.m3u"), "--no-download", "--no-refresh")
    [name] = files("list", "Tape")
    assert (cfg.tracks_dir / f"{name}.mp3").read_bytes() == b"ID3 mine"
