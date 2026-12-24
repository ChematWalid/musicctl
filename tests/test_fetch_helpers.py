"""The programs that read remote playlists: songs without a link are passed on, too."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.helpers import HELPERS_DIR
from musicctl.sources.spotify.spotdl_cli import SECRET_VARIABLE

SPOTAPI = """
import json, os
class PublicPlaylist:
    def __init__(self, pid): pass
    def get_playlist_info(self): return {"name": "Mix"}
    def paginate_playlist(self): yield {"items": [{"itemV2": {"data": d}} for d in json.loads(os.environ["ITEMS"])]}
"""
YTMUSICAPI = """
import json, os
class YTMusic:
    def get_playlist(self, pid, limit): return {"title": "Mix", "tracks": json.loads(os.environ["ITEMS"])}
"""
TIDE = {
    "__typename": "Track",
    "uri": "spotify:track:abc",
    "name": "Tide",
    "artists": {"items": [{"profile": {"name": "Juno Reed"}}]},
}
OWN = {"__typename": "LocalTrack", "uri": "spotify:local:Mira+Vale:Harbour:Demo%3A+Tape:200"}
EPISODE = {"__typename": "Episode", "uri": "spotify:episode:abc", "name": "Talk"}
EMPTY = {"list_name": "Mix"}


def fetch(tmp_path: Path, helper: str, package: str, items: list[Any], *args: str) -> list[dict[str, Any]]:
    name = "spotapi" if package is SPOTAPI else "ytmusicapi"
    (tmp_path / f"{name}.py").write_text(package, encoding="utf-8")
    env = os.environ | {
        "PYTHONPATH": str(tmp_path),
        "ITEMS": json.dumps(items),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    cmd = [sys.executable, str(HELPERS_DIR / helper), *args]
    done = subprocess.run(cmd, env=env, capture_output=True, encoding="utf-8", check=True)
    found: list[dict[str, Any]] = json.loads(done.stdout)
    return found


@pytest.mark.parametrize(
    ("items", "songs", "empty"),
    [
        ([TIDE, OWN, EPISODE], [("abc", "Juno Reed", "Tide", 1), ("", "Mira Vale", "Demo: Tape", 2)], False),
        ([OWN], [("", "Mira Vale", "Demo: Tape", 1)], True),
        ([EPISODE], [], True),
    ],
)
def test_spotify(tmp_path: Path, items: list[Any], songs: list[Any], empty: bool) -> None:
    url = "https://open.spotify.com/playlist/xyz"
    found = fetch(tmp_path, "spotify_playlist_tracks.py", SPOTAPI, items, json.dumps([url]))
    assert (EMPTY in found) is empty
    named = [song for song in found if song != EMPTY]
    assert [(s["song_id"], s["artist"], s["name"], s["list_position"]) for s in named] == songs
    assert all(bool(song["url"]) == bool(song["song_id"]) for song in named)


def test_youtube_music(tmp_path: Path) -> None:
    gone = {"videoId": None, "title": "Tide", "artists": [{"name": "Juno Reed"}]}
    there = gone | {"videoId": "abc", "title": "Harbour"}
    found = fetch(tmp_path, "ytm_playlists.py", YTMUSICAPI, [gone, there, {"title": None}], "", '["PL1"]')
    assert [(s["song_id"], s["url"][-3:], s["name"]) for s in found] == [
        ("", "", "Tide"),
        ("ytm:abc", "abc", "Harbour"),
    ]
    assert EMPTY in fetch(tmp_path, "ytm_playlists.py", YTMUSICAPI, [gone], "", '["PL1"]')


def test_spotdl_gets_the_secret_and_passes_it_on_to_nobody(tmp_path: Path) -> None:
    console = tmp_path / "spotdl" / "console.py"
    console.parent.mkdir()
    console.write_text(
        "import json, os, sys\ndef console_entry_point(): print(json.dumps([sys.argv, dict(os.environ)]))\n",
        encoding="utf-8",
    )
    env = os.environ | {"PYTHONPATH": str(tmp_path), SECRET_VARIABLE: "made-up"}
    cmd = [sys.executable, str(HELPERS_DIR / "spotdl_secret.py"), "save", "saved"]
    done = subprocess.run(cmd, env=env, capture_output=True, encoding="utf-8", check=True)
    arguments, environment = json.loads(done.stdout)
    assert arguments == ["spotdl", "save", "saved", "--client-secret", "made-up"]
    assert SECRET_VARIABLE not in environment
