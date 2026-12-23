"""A YouTube Music account in a file, behind a stand-in for the package `ytmusicapi` that the helpers import."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.download import spotdl_env
from musicctl.platform import folders

NAMES = ("Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four")
EXTRA: dict[str, Any] = {
    "refused": [],  # ids that cannot be added
    "shown_as": {},  # id -> the one that the playlist has for it afterwards
    "results": {},  # searched text -> ids; else the songs of that name
    "facts": {},  # id -> more of a search result: seconds, album
    "breaks": "",  # what fails: "add", "remove"
    "log": [],  # what was changed, in order
}

FAKE_YTMUSICAPI = """
import json, os
from .exceptions import YTMusicServerError
DB = os.environ["FAKE_YTM_DB"]
def load(): return json.load(open(DB, encoding="utf-8"))
def store(db): json.dump(db, open(DB, "w", encoding="utf-8"))
class YTMusic:
    def __init__(self, auth=None): self.auth = auth
    def search(self, text, filter, limit):
        db = load()
        with open(DB.replace("ytm.json", "ytm_searches"), "a", encoding="utf-8") as f: print(text, file=f)
        assert self.auth is None  # it would be in the history of the account
        named = [i for i, name in db["songs"].items() if name.replace(" - ", " ") == text]
        found = []
        for i in db["results"].get(text, named):
            artist, title = db["songs"][i].split(" - ", 1)
            facts = db["facts"].get(i, {})
            found.append({"videoId": i, "title": title, "artists": [{"name": artist}],
                          "duration_seconds": facts.get("seconds", 5), "album": {"name": facts.get("album")}})
        return found
    def get_library_playlists(self, limit):
        db = load()
        return [{"playlistId": "PL1", "title": "Mix", "owned": True}] if db["exists"] else []
    def create_playlist(self, name, description, privacy):
        db = load(); db.update(exists=True, tracks=[]); db["log"].append(["create"]); store(db); return "PL1"
    def delete_playlist(self, playlist_id):
        db = load(); db.update(exists=False, tracks=[]); db["log"].append(["delete"]); store(db)
    def remove_playlist_items(self, playlist_id, items):
        db = load()
        if db["breaks"] == "remove": raise ConnectionError("the network is gone")
        gone = {int(item["setVideoId"]) for item in items}
        db["tracks"] = [v for n, v in enumerate(db["tracks"]) if n not in gone]
        db["log"].append(["remove", len(gone)]); store(db); return "STATUS_SUCCEEDED"
    def add_playlist_items(self, playlist_id, video_ids, duplicates):
        db = load()
        if db["breaks"] == "add": raise YTMusicServerError("Server returned HTTP 401: Unauthorized.")
        if set(video_ids) & set(db["refused"]): raise YTMusicServerError("Server returned HTTP 400: Bad Request.")
        db["tracks"] += [db["shown_as"].get(v, v) for v in video_ids]
        db["log"].append(["add", len(video_ids)]); store(db); return {"status": "STATUS_SUCCEEDED"}
    def get_playlist(self, playlist_id, limit):
        db = load()
        if not db["exists"]: raise KeyError("Unable to find 'contents'")
        tracks = []
        for n, i in enumerate(db["tracks"]):
            artist, title = db["songs"][i].split(" - ", 1)
            tracks.append({"videoId": None if i in db["dead"] else i, "setVideoId": str(n), "title": title,
                           "artists": [{"name": artist}], "duration_seconds": 5, "isAvailable": i not in db["dead"]})
        count = len(tracks) + db["hidden"]
        if db["lose_page"]:  # ytmusicapi returns what it has when a page is lost
            db["lose_page"] -= 1; store(db); tracks = tracks[:db["lose_page"]]
        return {"trackCount": count, "tracks": tracks}
"""


class YTMusic:
    name = "ytmusic"

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.db = tmp / "ytm.json"
        songs = {f"v{i}": label for i, label in enumerate(NAMES, 1)}
        self.db.write_text(
            json.dumps(
                {
                    "songs": songs,
                    "tracks": [],
                    "exists": False,
                    "dead": [],
                    "hidden": 0,
                    "lose_page": 0,
                    **EXTRA,
                }
            )
        )
        (tmp / "pylib").mkdir()
        package = tmp / "pylib" / "ytmusicapi"
        package.mkdir()
        (package / "__init__.py").write_text(FAKE_YTMUSICAPI)
        (package / "exceptions.py").write_text("class YTMusicServerError(Exception): pass\n")
        monkeypatch.setenv("PYTHONPATH", str(tmp / "pylib"))
        monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")  # tests compare all files before and after
        monkeypatch.setenv("FAKE_YTM_DB", str(self.db))
        monkeypatch.setattr(spotdl_env, "spotdl_python", lambda: sys.executable)
        monkeypatch.setattr(spotdl_env, "RETRY_DELAY_SECONDS", 0.0)
        auth = Path(folders.CONFIG).expanduser() / "ytmusic_auth.json"
        auth.parent.mkdir(parents=True)
        auth.write_text("{}")

    def get(self, key: str) -> Any:
        return json.loads(self.db.read_text())[key]

    def set(self, **values: Any) -> None:
        self.db.write_text(json.dumps({**json.loads(self.db.read_text()), **values}))

    tracks = property(lambda self: self.get("tracks"), lambda self, v: self.set(tracks=v))  # type: ignore[assignment]
    songs = property(lambda self: self.get("songs"), lambda self, v: self.set(songs=v))  # type: ignore[assignment]
    exists = property(lambda self: self.get("exists"), lambda self, v: self.set(exists=v))  # type: ignore[assignment]

    def searches(self) -> list[str]:
        """What was searched since this was asked last."""
        file = self.db.with_name("ytm_searches")
        found = file.read_text(encoding="utf-8").splitlines() if file.is_file() else []
        file.write_text("")
        return found

    def break_reads(self) -> None:
        self.set(lose_page=4)  # every read returns a different, incomplete list
