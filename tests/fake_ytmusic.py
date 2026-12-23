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
    "refused": [],
    "shown_as": {},
    "results": {},
    "facts": {},
    "unlisted": [],
    "no_count": False,
    "unseen": [],
    "late": 0,
    "before": None,
    "changes": 0,
    "breaks": "",
    "log": [],
}
"""
What the stand-in does beyond adding, removing and listing.

- refused: ids that cannot be added
- shown_as: by id, the one that the playlist has for it afterwards
- results: ids by searched text; else the songs of that name
- facts: by id, more of a search result: seconds, album
- unlisted: ids that are only counted
- no_count: YouTube does not say how many songs there are
- unseen: ids that are neither listed nor counted yet
- late: how many times the playlist is still shown as it was before a push
- before: what it shows then
- changes: each gives new entry ids
- breaks: what fails, "add" or "remove"
- log: what was changed, in order
"""

FAKE_YTMUSICAPI = """
import json, os, time
from .exceptions import YTMusicServerError
DB = os.environ["FAKE_YTM_DB"]
def load(): return json.load(open(DB, encoding="utf-8"))
def store(db): json.dump(db, open(DB, "w", encoding="utf-8"))
time.sleep = lambda seconds: None
def keep(db):
    if db["late"] and db["before"] is None: db["before"] = [db["tracks"], db["changes"]]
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
        gone = {int(item["setVideoId"].split(".")[1]) for item in items}
        db["tracks"] = [v for n, v in enumerate(db["tracks"]) if n not in gone]
        db["changes"] += 1; db["log"].append(["remove", len(gone)]); store(db); return "STATUS_SUCCEEDED"
    def add_playlist_items(self, playlist_id, video_ids, duplicates):
        db = load()
        if db["breaks"] == "add": raise YTMusicServerError("Server returned HTTP 401: Unauthorized.")
        if set(video_ids) & set(db["refused"]): raise YTMusicServerError("Server returned HTTP 400: Bad Request.")
        keep(db)
        db["tracks"] = db["tracks"] + [db["shown_as"].get(v, v) for v in video_ids]
        db["log"].append(["add", len(video_ids)]); store(db); return {"status": "STATUS_SUCCEEDED"}
    def get_playlist(self, playlist_id, limit):
        db = load()
        if not db["exists"]: raise KeyError("Unable to find 'contents'")
        tracks, listed, changes = [], db["tracks"], db["changes"]
        if db["before"] is not None and db["late"]:
            (listed, changes), db["late"] = db["before"], db["late"] - 1; store(db)
        elif db["before"] is not None:
            db["before"] = None; store(db)
        unlisted = [i for i in listed if i in db["unlisted"]]
        for n, i in enumerate(listed):
            if i in unlisted or i in db["unseen"]: continue
            artist, title = db["songs"][i].split(" - ", 1)
            tracks.append({"videoId": None if i in db["dead"] else i, "setVideoId": f"{changes}.{n}", "title": title,
                           "artists": [{"name": artist}], "duration_seconds": 5, "isAvailable": i not in db["dead"]})
        count = len(tracks) + len(unlisted) + db["hidden"]
        if db["lose_page"]:  # ytmusicapi returns what it has when a page is lost
            db["lose_page"] -= 1; store(db); tracks = tracks[:db["lose_page"]]
        return {"trackCount": None if db["no_count"] else count, "tracks": tracks}
"""


class YTMusic:
    name = "ytmusic"

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Tests compare all files before and after, so Python writes no bytecode."""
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
        monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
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
        """Every read returns a different, incomplete list."""
        self.set(lose_page=4)
