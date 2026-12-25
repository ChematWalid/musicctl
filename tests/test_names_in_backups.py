"""Names in a backup of somebody else: what cannot be seen goes, and real names of any script stay."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from tests.test_backup import backup, library, rebuild, run

SONG = b"#EXTM3U\n../tracks/Alpha - One.mp3\n"
PIN = {"file": "Alpha - One.mp3", "title": "Alpha - One", "duration": 1, "position": "end"}
REAL = (
    "أغاني الليل",
    "می\u200cخواهم",
    "\u200fשירים\u200e",
    "夜の歌\u3000ベスト",
    "👩\u200d👩\u200d👧 Family",
    "❤\ufe0f Love",
    "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f England",
    "हिन्दी क्\u200dष",
)


@pytest.fixture
def archive(sandbox: Path) -> Path:
    return backup(sandbox)


@pytest.fixture
def new(tmp_path: Path) -> Path:
    return library(tmp_path / "new")


def lists(root: Path, folder: str = "lists") -> set[str]:
    return {path.stem for path in (root / folder).glob("*.m3u8")}


@pytest.mark.parametrize("name", REAL)
def test_real_names_stay(archive: Path, new: Path, name: str) -> None:
    theme = {f"themes/{name}.toml": b"corners = 1"}
    rebuild(archive, lambda m: m.update({f"playlists/{name}.m3u8": SONG, **theme}))
    assert run(new, "restore", str(archive)) == 0
    assert lists(new) == {name} and (new / "themes" / f"{name}.toml").is_file()


@pytest.mark.parametrize("odd", ["\u009b31mRed", "Red\u202e", "\u2067\x7fRed", "Red\u2028"])
def test_what_cannot_be_seen_goes_and_what_belongs_to_the_name_comes_along(
    archive: Path, new: Path, odd: str
) -> None:
    clean = "31mRed" if "31m" in odd else "Red"
    members = {
        f"playlists/{odd}.m3u8": SONG,
        f"themes/{odd}.toml": b"corners = 1",
        "state/local_additions.json": json.dumps({odd: [PIN]}).encode(),
        "state/synced_playlists.json": json.dumps({"spotify": [odd]}).encode(),
        "config.toml": f"[gui]\ntheme = {json.dumps(odd)}\nkeep_colours = [{json.dumps(odd)}]\n".encode(),
    }
    rebuild(archive, lambda m: m.update(members))
    assert run(new, "restore", str(archive)) == 0
    assert lists(new) == {clean} and [p.stem for p in (new / "themes").iterdir()] == [clean]
    assert list(json.loads((new / "st/local_additions.json").read_text(encoding="utf-8"))) == [clean]
    assert json.loads((new / "st/synced_playlists.json").read_text(encoding="utf-8")) == {"spotify": [clean]}
    gui = tomllib.loads((new / "config.toml").read_text(encoding="utf-8"))["gui"]
    assert (gui["theme"], gui["keep_colours"]) == (clean, [clean])


def test_two_names_that_look_the_same_are_two_playlists(archive: Path, new: Path) -> None:
    names = ("red", "Red\u202e", "Red\u202d", "\u202e")
    rebuild(archive, lambda m: m.update({f"playlists/{name}.m3u8": SONG for name in names}))
    for _ in range(2):
        assert run(new, "restore", str(archive)) == 0
        assert lists(new) == {"red", "Red (2)", "Red (3)", "Unnamed"}


def test_a_theme_does_not_get_the_name_of_one_of_musicctl(archive: Path, new: Path) -> None:
    rebuild(archive, lambda m: m.update({"themes/Paper\u202e.toml": b"corners = 1"}))
    assert run(new, "restore", str(archive)) == 0
    assert [path.name for path in (new / "themes").iterdir()] == ["Paper (2).toml"]


def test_a_playlist_that_the_user_has_keeps_its_name(sandbox: Path) -> None:
    odd = "Mine\u202e\u009b"
    path = sandbox / "Playlists" / f"{odd}.m3u8"
    path.write_bytes(SONG)
    archive = backup(sandbox)
    path.write_bytes(b"#EXTM3U\n")
    assert run(sandbox, "restore", str(archive)) == 0
    assert lists(sandbox, "Playlists") == {odd} and "Alpha - One" in path.read_text(encoding="utf-8")
    path.unlink()
    assert run(sandbox, "restore", str(archive)) == 0
    assert lists(sandbox, "Playlists") == {"Mine"}


def test_an_error_shows_no_such_characters(
    archive: Path, new: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rebuild(archive, lambda m: m.update({"playlists/Red\u009b\u202e.m3u8": b"#EXTM3U\n../..\n"}))
    assert run(new, "restore", str(archive)) == 1
    told = capsys.readouterr()
    assert "Red" in told.err and not {"\u009b", "\u202e"} & set(told.out + told.err)
