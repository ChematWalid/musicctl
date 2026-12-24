"""Genre tagging: providers, cache, in-place writes, the command."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.tag_writing import write_fields
from musicctl.lyrics import files as lyrics
from musicctl.lyrics.lrc import LyricLine
from musicctl.query.stages import Run, execute
from musicctl.tagging import GENRE_PROVIDERS
from musicctl.tagging import musicbrainz as mb
from musicctl.tagging.genres import tag_genres
from tests.fakes import FakeServer


class CountingProvider:
    name = "fakegenres"
    min_interval = 0.0

    def __init__(self) -> None:
        self.calls: list[str] = []

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        self.calls.append(artist)
        return {"Alpha": ["synth-pop", "electropop", "pop"], "Beta": ["hip hop"]}.get(artist, [])


@pytest.fixture
def tagged(cfg: MusicConfig) -> MusicConfig:
    for stem in ("Alpha - One", "Alpha - Two", "Beta - Two", "Gamma - Three"):
        path = cfg.tracks_dir / f"{stem}.mp3"
        path.write_bytes(b"")
        ID3().save(path)
        tags = EasyID3(path)
        tags["artist"] = stem.split(" - ")[0] + ("/Featured" if stem == "Alpha - Two" else "")
        tags.save()
    (cfg.tracks_dir / "Delta - Four.mp3").unlink()
    (cfg.tracks_dir / "Alpha - One.mp3").unlink()
    return cfg


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> CountingProvider:
    fake = CountingProvider()
    monkeypatch.setitem(GENRE_PROVIDERS._items, fake.name, fake)
    return fake


def genre(path: Path) -> list[str]:
    return list(EasyID3(path).get("genre", []))


def test_writes_genres_and_caches_per_artist(tagged: MusicConfig, provider: CountingProvider) -> None:
    """
    Hardlinks in the folders of playlists stay valid. "Alpha/Featured" counts as its first artist. Tagged
    files are skipped, and Gamma is known as unknown.
    """
    alpha = tagged.tracks_dir / "Alpha - Two.mp3"
    link = tagged.playlists_dir / "Mix" / alpha.name
    link.parent.mkdir()
    os.link(alpha, link)
    report = tag_genres(tagged, ["fakegenres"], max_genres=2)
    assert genre(alpha) == ["Synth-Pop", "Electropop"]
    assert genre(tagged.tracks_dir / "Beta - Two.mp3") == ["Hip Hop"]
    assert link.samefile(alpha)
    assert (report.tagged, report.no_genre_found, report.lookups) == (2, 1, 3)
    assert sorted(provider.calls) == ["Alpha", "Beta", "Gamma"]
    again = tag_genres(tagged, ["fakegenres"])
    assert (again.already_tagged, again.lookups) == (2, 0)
    cache = json.loads((tagged.state_dir / "genre_cache.json").read_text())
    assert cache["gamma"]["genres"] == []


def test_dry_run_writes_nothing_and_overwrite_replaces(
    tagged: MusicConfig, provider: CountingProvider
) -> None:
    beta = tagged.tracks_dir / "Beta - Two.mp3"
    report = tag_genres(tagged, ["fakegenres"], dry_run=True)
    assert report.tagged == 2 and genre(beta) == []
    tags = EasyID3(beta)
    tags["genre"] = ["Wrong"]
    tags.save()
    tag_genres(tagged, ["fakegenres"], overwrite=True)
    assert genre(beta) == ["Hip Hop"]


def test_tag_command(
    tagged: MusicConfig, provider: CountingProvider, sandbox: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["-c", str(sandbox / "config.toml"), "tag", "genres", "--source", "fakegenres", "--json"]) == 0
    )
    assert json.loads(capsys.readouterr().out)["data"]["tagged"] == 2


def test_musicbrainz_filters_to_official_genres(sandbox: Path, fake: tuple[FakeServer, str]) -> None:
    server, url = fake
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + f'\n[tagging]\nmusicbrainz_api = "{url}"\n', encoding="utf-8")
    cfg = load_config(path)
    server.routes[("GET", "/genre/all")] = b"pop rap\nelectropop\ntrap pop\n"
    server.routes[("GET", "/artist/")] = {
        "artists": [
            {
                "name": "Chase Atlantic",
                "score": 100,
                "tags": [
                    {"name": "2010s", "count": 5},
                    {"name": "electropop", "count": 1},
                    {"name": "pop rap", "count": 2},
                ],
            },
        ]
    }
    mb.official_genres.cache_clear()
    assert GENRE_PROVIDERS.get("musicbrainz").artist_genres(cfg, "Chase Atlantic") == [
        "pop rap",
        "electropop",
    ]
    assert GENRE_PROVIDERS.get("musicbrainz").artist_genres(cfg, "Someone Else") == []


def test_adding_a_provider_retries_artists_without_genres(
    tagged: MusicConfig, provider: CountingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Only the artist without a genre is looked up again, and only with the provider that was not tried yet.
    """
    tag_genres(tagged, ["fakegenres"])
    assert provider.calls.count("Gamma") == 1

    class Second(CountingProvider):
        name = "second"

        def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
            self.calls.append(artist)
            return ["jazz"] if artist == "Gamma" else []

    second = Second()
    monkeypatch.setitem(GENRE_PROVIDERS._items, "second", second)
    before = len(provider.calls)
    report = tag_genres(tagged, ["fakegenres", "second"])
    assert second.calls == ["Gamma"]
    assert len(provider.calls) == before
    assert report.tagged == 1 and genre(tagged.tracks_dir / "Gamma - Three.mp3") == ["Jazz"]


def test_writing_tags_keeps_the_added_time_but_is_noticed(tagged: MusicConfig) -> None:
    """The caches are filled first. Without the lyrics file, only the audio file itself has changed."""
    path = tagged.tracks_dir / "Gamma - Three.mp3"
    old = time.time() - 90 * 86400
    os.utime(path, (old, old))

    def found(pipeline: str) -> bool:
        tracks = execute(pipeline, Run(open_app(tagged), refresh=False))
        return path.name in [t.filename for t in tracks]

    assert not found("library | where genre:rock") and not found('search "quiet words"')
    assert not found("library | where added<30")
    write_fields(path, {"genre": ["Rock"]})
    assert found("library | where genre:rock")
    lyrics.write(path, [LyricLine(1000, "quiet words")], tagged.playlists_dir)
    lyrics.sidecar(path).unlink()
    assert found('search "quiet words"')
    assert not found("library | where added<30")
