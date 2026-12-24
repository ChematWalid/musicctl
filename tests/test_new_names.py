"""Every command that makes a playlist answers with the name that it has now: programs go on with that one."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.core.store import PlaylistStore


@pytest.mark.parametrize("typed", ["Road/trip", "CON", "Gym."])
def test_the_name_that_is_stored_is_in_the_answer(
    cfg: MusicConfig, tmp_path: Path, capsys: pytest.CaptureFixture[str], typed: str
) -> None:
    """Windows has no file called CON: it is CON_ there."""
    song = sorted(cfg.tracks_dir.glob("*.mp3"))[0]
    tracks, rows = tmp_path / "in.m3u8", tmp_path / "in.json"
    tracks.write_text(f"#EXTM3U\n#EXTINF:-1,{song.stem}\n{song.name}\n", encoding="utf-8")
    rows.write_text(json.dumps([{"url": str(song)}]), encoding="utf-8")
    store = PlaylistStore(cfg)
    stored = store.resolve(typed)

    def run(*args: str) -> Any:
        capsys.readouterr()
        assert main(["-c", str(cfg.path), "--json", *args]) == 0
        return json.loads(capsys.readouterr().out)["data"]

    assert run("undo", "--list", "--", typed)["playlist"] == stored
    assert run("playlist", "create", "--", typed)["playlist"] == stored
    assert run("add", f"--playlist={typed}", "--", str(song))["results"][0]["playlist"] == stored
    assert (
        run("batch", f"--playlist={typed}", "--", str(rows))["items"][0]["results"][0]["playlist"] == stored
    )
    assert run("import", f"--playlist={typed}", "--", str(tracks))["imports"][0]["playlist"] == stored
    assert run("query", "--", f'library | add -- "{typed}"')["actions"][0]["playlist"] == stored
    assert run("add", "--playlist=Base", "--", str(song))
    assert list(run("merge", f"--playlist={typed}", "--", "Base")["results"]) == [stored]
    assert run("playlist", "rename", "--", "Base", f"{typed}/{typed}")["playlist"] in store.names()
    assert stored in store.names()
