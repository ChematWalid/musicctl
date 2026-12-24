"""A command that fails says why in one line, and with `--json` in one object. No network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from musicctl.core.config import MusicConfig
from musicctl.core.store import PlaylistStore
from tests.fake_downloaders import Downloaders, video
from tests.test_regressions import cli

GONE = video("gone", "Harbour", "Juno Reed") | {"gone": True}
LINK = "https://music.youtube.com/watch?v=" + GONE["id"]


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Downloaders:
    fake = Downloaders(tmp_path / "bin", monkeypatch)
    fake.set(youtube=[GONE], broken=("spotdl",))
    return fake


@pytest.mark.parametrize(
    ("words", "why"),
    [
        ((LINK,), "yt-dlp cannot download it: ERROR: [youtube] gone0000000: Video unavailable"),
        (("--artist", "Juno Reed", "--title", "Harbour"), "No video of the song could be downloaded"),
    ],
    ids=["a link", "a search"],
)
def test_a_download_that_fails(
    cfg: MusicConfig, web: Downloaders, capsys: pytest.CaptureFixture[str], words: tuple[str, ...], why: str
) -> None:
    assert cli(cfg, "--json", "add", *words, "-p", "Mix") == 1
    answer = json.loads(capsys.readouterr().out)
    assert answer["error"]["type"] == "DownloadError" and why in answer["error"]["message"]
    assert "\n" not in answer["error"]["message"]


def test_a_disk_that_refuses(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied", "Mix.m3u8")

    monkeypatch.setattr(PlaylistStore, "save", refuse)
    assert cli(cfg, "--json", "playlist", "create", "Mix") == 1
    assert "Permission denied" in json.loads(capsys.readouterr().out)["error"]["message"]


def test_a_reader_that_went_away_is_no_error(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    def close(*_: object, **__: object) -> None:
        raise BrokenPipeError

    monkeypatch.setattr(PlaylistStore, "save", close)
    with pytest.raises(BrokenPipeError):
        cli(cfg, "playlist", "create", "Mix")
