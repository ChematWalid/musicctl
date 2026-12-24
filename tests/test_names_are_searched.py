"""A name is only ever words to search: spotDL takes some texts for a file, an option, a link or a whole library."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.download import resolver
from musicctl.errors import MusicctlError
from tests.fake_downloaders import Downloaders

SPECIAL = [
    *(r"\\host.invalid\share\x.spotdl", "songs.spotdl"),
    *("album:Harbour", "Juno playlist: Reed", "artist: Unknown"),
    *(
        "saved",
        "all-user-playlists",
        "all-saved-playlists",
        "all-user-followed-artists",
        "all-user-saved-albums",
    ),
    *(
        "https://open.spotify.com/playlist/abc",
        "x https://spotify.link/abc",
        "https:/intl-de//spotify.link/abc",
    ),
    *("youtube.com/intl-de/playlist?list=PLabc", "music.youtube.com/watch?v=abc"),
    *("--ffmpeg=/some/program", "--output=/some where", "-x"),
]
ORDINARY = [
    *("AC/DC - T.N.T.", "Title: Subtitle", "A | B", "Juno Reed - Saved", "Saved by the Bell", "All-Star"),
    *("Jay-Z - 99", "The Artist - Album", "Playlist", "بحر"),
]


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What spotDL is given; it finds nothing."""
    queries: list[str] = []

    def spotdl(query: str, *_args: object, **_options: object) -> None:
        queries.append(query)
        raise RuntimeError("nothing found")

    monkeypatch.setattr(resolver, "download_via_spotdl", spotdl)
    return queries


@pytest.fixture
def youtube(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    return Downloaders(tmp_path / "programs", monkeypatch)


@pytest.mark.parametrize("name", SPECIAL)
def test_spotdl_is_not_given_a_name_that_it_takes_for_more(
    cfg: MusicConfig, asked: list[str], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Dashes before a title are dropped, but not those of a text without artist and title."""
    song = {"query" if name.startswith("-") else "title": name}
    with pytest.raises(MusicctlError, match="spotDL"):
        resolver.resolve_and_download(cfg, **song, searches=("spotdl",))
    monkeypatch.setattr(resolver, "download_same_song", lambda _cfg, song, *_args: song)
    assert resolver.resolve_and_download(cfg, **song) == name
    assert asked == []


@pytest.mark.parametrize("name", ORDINARY)
def test_spotdl_is_given_an_ordinary_name(cfg: MusicConfig, asked: list[str], name: str) -> None:
    with pytest.raises(RuntimeError, match="nothing found"):
        resolver.resolve_and_download(cfg, title=name, searches=("spotdl",))
    assert asked == [name]


@pytest.mark.parametrize("command", ["import", "batch", "batch query", "add"])
def test_no_command_gives_it_to_spotdl(
    cfg: MusicConfig, asked: list[str], youtube: Downloaders, tmp_path: Path, command: str
) -> None:
    song = {"title": r"\\host.invalid\share\x.spotdl"}
    playlist, rows, texts = (tmp_path / name for name in ("a.jspf", "b.json", "c.json"))
    playlist.write_text(json.dumps({"playlist": {"title": "Party", "track": [song]}}))
    rows.write_text(json.dumps([song | {"playlist": "Party"}]))
    texts.write_text(json.dumps([{"query": "--ffmpeg=/some/program", "playlist": "Party"}]))
    args = {
        "import": ["import", str(playlist)],
        "batch": ["batch", str(rows)],
        "batch query": ["batch", str(texts)],
        "add": ["add", "--title", song["title"], "-p", "Party"],
    }
    assert main(["-c", str(cfg.path), *args[command]]) == 1
    assert asked == [] and any("ytsearch" in call[-1] for call in youtube.calls())
