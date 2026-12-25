"""Two runs of `tag` at the same time: the notes of both about what was not found are kept."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.core.config import MusicConfig
from musicctl.lyrics.cache import MissCache
from musicctl.server import Service
from musicctl.tagging import GENRE_PROVIDERS, fill
from musicctl.tagging.genres import GenreCache
from musicctl.tagging.releases import Release, Releases
from tests.test_tags_beside_changes import tagged

NOW = datetime(2026, 1, 31, tzinfo=UTC)
LONG_AGO = NOW - timedelta(days=60)

type Ask = Callable[..., dict[str, Any]]


class Answers:
    """What a service finds, in this order; `meanwhile` is run once, before the first answer is given."""

    name = "slow"
    min_interval = 0.0

    def __init__(self) -> None:
        self.found: list[bool] = []
        self.meanwhile: Callable[[], object] | None = None

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def next(self) -> bool:
        found = self.found.pop(0)
        if happens := self.meanwhile:
            self.meanwhile = None
            happens()
        return found

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        return ["pop"] if self.next() else []


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> Answers:
    slow = Answers()
    monkeypatch.setitem(GENRE_PROVIDERS._items, "musicbrainz", slow)
    release = Release("Album", 2001, "group")
    monkeypatch.setattr(Releases, "find", lambda self, song: release if slow.next() else None)
    monkeypatch.setattr(fill, "get_bytes", lambda *_: b"\xff\xd8\xff")
    return slow


@pytest.fixture
def ask(cfg: MusicConfig, sandbox: Path, answers: Answers) -> Ask:
    for path in cfg.tracks_dir.iterdir():
        path.unlink()
    for artist in ("Alpha", "Beta"):
        tagged(cfg.tracks_dir / f"{artist} - Song.mp3", artist=artist, title="Song")
    service = Service(sandbox / "config.toml")

    def tag(what: str, artist: str) -> dict[str, Any]:
        answer = service.command(["query", f"library | where artist:{artist} | tag {what}"])
        assert answer["ok"], answer["error"]
        return answer

    return tag


def noted(cfg: MusicConfig, what: str) -> set[str]:
    """The artists that are noted as not found."""
    name = {"genres": "genre_cache", "clean": "release_misses", "cover": "cover_misses"}[what]
    rows = json.loads((cfg.state_dir / f"{name}.json").read_text(encoding="utf-8"))
    return {key.split()[0] for key, row in rows.items() if what != "genres" or not row["genres"]}


@pytest.mark.parametrize("what", ["genres", "clean", "cover"])
def test_the_notes_of_both_are_kept(cfg: MusicConfig, answers: Answers, ask: Ask, what: str) -> None:
    answers.found = [False, False]
    answers.meanwhile = lambda: ask(what, "beta")
    ask(what, "alpha")
    assert noted(cfg, what) == {"alpha", "beta"}


@pytest.mark.parametrize("what", ["genres", "clean", "cover"])
def test_what_one_finds_is_not_missing_any_more(
    cfg: MusicConfig, answers: Answers, ask: Ask, what: str
) -> None:
    answers.found = [True, False]
    answers.meanwhile = lambda: ask(what, "alpha")
    ask(what, "alpha")
    assert noted(cfg, what) == set()


def test_genres_that_the_other_run_found_stay(cfg: MusicConfig, answers: Answers, ask: Ask) -> None:
    answers.found = [False, True]
    answers.meanwhile = lambda: ask("genres", "alpha")
    ask("genres", "alpha")
    assert noted(cfg, "genres") == set()


def test_a_new_note_is_not_replaced_by_the_one_that_expired(tmp_path: Path) -> None:
    old = MissCache(tmp_path, "misses", LONG_AGO)
    old.miss("song")
    old.save()
    one, other = (MissCache(tmp_path, "misses", NOW) for _ in range(2))
    one.miss("song")
    one.save()
    other.miss("another")
    other.save()
    kept = MissCache(tmp_path, "misses", NOW)
    assert kept.recently_missed("song") and kept.recently_missed("another")


@pytest.mark.parametrize(("before", "asked"), [(NOW, ["one", "two"]), (LONG_AGO, ["two"])])
def test_who_was_asked_for_genres_is_joined_unless_it_was_long_ago(
    tmp_path: Path, before: datetime, asked: list[str]
) -> None:
    one, other = GenreCache(tmp_path), GenreCache(tmp_path)
    one.put("Alpha", [], before, ["one"])
    one.save()
    other.put("Alpha", [], NOW, ["two"])
    other.save()
    assert GenreCache(tmp_path).tried("Alpha") == asked
