"""What the lists say to somebody who has no music yet: what comes next, and nothing where a script reads."""

from __future__ import annotations

import pytest

from musicctl.app import App
from musicctl.cli import main
from musicctl.core.config import MusicConfig


@pytest.mark.parametrize(
    ("command", "said", "next_step"),
    [
        ("albums", "There is no music yet.", "musicctl library add FOLDER"),
        ("artists", "There is no music yet.", "musicctl library add FOLDER"),
        ("list", "There are no playlists yet.", "musicctl add URL -p PLAYLIST"),
    ],
)
def test_an_empty_list_leads_on(
    command: str, said: str, next_step: str, cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    for path in (*cfg.tracks_dir.iterdir(), *cfg.playlists_dir.iterdir()):
        path.unlink()
    assert main(["-c", str(cfg.path), command]) == 0
    shown = capsys.readouterr()
    assert said in shown.err and next_step in shown.err
    assert not shown.out.strip()


def test_a_kind_that_nothing_has_is_no_empty_library(
    cfg: MusicConfig, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["-c", str(cfg.path), "list", "--playlists", "--kind=smart"]) == 0
    assert "no playlists yet" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("players", "said"),
    [
        (
            {"cmus": True, "cliamp": False},
            "Refreshed 1 playlist in cmus. Not there, or not complete: cliamp.",
        ),
        ({"cliamp": False}, "No player was refreshed. Not there, or not complete: cliamp."),
        ({"cmus": True, "mpd": True}, "Refreshed 1 playlist in cmus, mpd."),
    ],
)
def test_a_refresh_says_in_words_which_players_have_it(
    players: dict[str, bool],
    said: str,
    cfg: MusicConfig,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(App, "refresh", lambda *_args, **_options: players)
    (cfg.playlists_dir / "Evening.m3u8").write_text("#EXTM3U\n", encoding="utf-8")
    assert main(["-c", str(cfg.path), "refresh", "-p", "Evening"]) == 0
    assert capsys.readouterr().out.strip() == said
