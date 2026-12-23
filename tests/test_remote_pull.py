"""`diff --remote`, `pull` and pushes that can be pulled back, against fake services."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.manifest import load_manifest
from musicctl.core.merged import record_merged
from musicctl.core.models import TrackResult
from musicctl.download import spotdl_env
from musicctl.ops.edit import add_track
from musicctl.platform import folders
from musicctl.remotes import load_base
from musicctl.sinks import http, jellyfin, remote_match
from musicctl.sinks.base import SINKS
from tests.conftest import executable
from tests.fakes import FakeServer

NAMES = ("Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four")


class Service:
    """What the tests edit on every fake service: `tracks` (ids) of the one playlist `Mix`."""

    name: str
    tracks: list[str]
    exists = False
    songs: dict[str, str]  # id -> "Artist - Title"

    def break_reads(self) -> None:
        raise NotImplementedError


class Subsonic(Service):
    name = "subsonic"

    def __init__(self, server: FakeServer) -> None:
        self.server, self.tracks = server, []
        self.songs = {f"s{i}": label for i, label in enumerate(NAMES, 1)}
        self.hidden = 0
        self.drop_updates = False
        for route in (
            self.getPlaylists,
            self.getPlaylist,
            self.getSong,
            self.search3,
            self.createPlaylist,
            self.updatePlaylist,
        ):
            server.routes[("GET", f"/rest/{route.__name__}")] = route

    @staticmethod
    def ok(**body: Any) -> dict[str, Any]:
        return {"subsonic-response": {"status": "ok", **body}}

    @staticmethod
    def failed() -> dict[str, Any]:
        return {"subsonic-response": {"status": "failed", "error": {"code": 70, "message": "not found"}}}

    def song(self, sid: str) -> dict[str, Any]:
        artist, title = self.songs[sid].split(" - ")
        return {"id": sid, "title": title, "artist": artist, "duration": 5}

    def getPlaylists(self, q: dict[str, list[str]]) -> Any:
        return self.ok(playlists={"playlist": [{"id": "p1", "name": "Mix"}] if self.exists else []})

    def getPlaylist(self, q: dict[str, list[str]]) -> Any:
        entry = [self.song(s) for s in self.tracks]
        return self.ok(playlist={"id": "p1", "songCount": len(entry) + self.hidden, "entry": entry})

    def getSong(self, q: dict[str, list[str]]) -> Any:
        return self.ok(song=self.song(q["id"][0])) if q["id"][0] in self.songs else self.failed()

    def search3(self, q: dict[str, list[str]]) -> Any:
        found = [self.song(s) for s, label in self.songs.items() if q["query"][0] in label]
        return self.ok(searchResult3={"song": found})

    def createPlaylist(self, q: dict[str, list[str]]) -> Any:
        self.exists, self.tracks = True, [s for s in q.get("songId", []) if s in self.songs]
        return self.ok(playlist={"id": "p1"})

    def updatePlaylist(self, q: dict[str, list[str]]) -> Any:
        if self.drop_updates:
            return self.failed()
        self.tracks += q["songIdToAdd"]
        return self.ok()

    def break_reads(self) -> None:
        self.server.routes[("GET", "/rest/getPlaylist")] = {"__status__": 500}


class Jellyfin(Service):
    name = "jellyfin"

    def __init__(self, server: FakeServer) -> None:
        self.server, self.tracks = server, []
        self.songs = {f"j{i}": label for i, label in enumerate(NAMES, 1)}
        self.lost = 0
        server.routes[("GET", "/Items")] = self.items
        server.routes[("POST", "/Playlists")] = self.create
        server.routes[("GET", "/Playlists/p1/Items")] = self.page
        server.routes[("POST", "/Playlists/p1/Items")] = self.add
        server.routes[("DELETE", "/Playlists/p1/Items")] = self.delete

    def song(self, sid: str, entry: int = 0) -> dict[str, Any]:
        artist, title = self.songs[sid].split(" - ")
        return {"Id": sid, "Name": title, "Artists": [artist], "PlaylistItemId": f"e{entry}"}

    def items(self, q: dict[str, list[str]]) -> Any:
        if q.get("IncludeItemTypes") == ["Playlist"]:
            return {"Items": [{"Id": "p1", "Name": "Mix"}] if self.exists else []}
        if "Ids" in q:
            return {"Items": [self.song(i) for i in q["Ids"][0].split(",") if i in self.songs]}
        return {"Items": [self.song(s) for s, label in self.songs.items() if q["searchTerm"][0] in label]}

    def create(self, q: dict[str, list[str]]) -> Any:
        self.exists, self.tracks = True, list(self.server.requests[-1][3]["Ids"])
        return {"Id": "p1"}

    def page(self, q: dict[str, list[str]]) -> Any:
        start, limit = int(q["StartIndex"][0]), int(q["Limit"][0])
        rows = [self.song(s, n) for n, s in enumerate(self.tracks)]
        return {"Items": rows[start : start + limit], "TotalRecordCount": len(rows) + self.lost}

    def add(self, q: dict[str, list[str]]) -> Any:
        self.tracks += q["Ids"][0].split(",")
        return {}

    def delete(self, q: dict[str, list[str]]) -> Any:
        gone = {int(e[1:]) for e in q["EntryIds"][0].split(",")}
        self.tracks = [t for n, t in enumerate(self.tracks) if n not in gone]
        return {}

    def break_reads(self) -> None:
        self.lost = 3  # says there are more, but never sends them


FAKE_YTMUSICAPI = """
import json, os
DB = os.environ["FAKE_YTM_DB"]
def load(): return json.load(open(DB, encoding="utf-8"))
def store(db): json.dump(db, open(DB, "w", encoding="utf-8"))
class YTMusic:
    def __init__(self, auth=None): self.auth = auth
    def search(self, label, filter, limit):
        return [{"videoId": i} for i, name in load()["songs"].items() if name == label]
    def get_library_playlists(self, limit):
        db = load()
        return [{"playlistId": "PL1", "title": "Mix", "owned": True}] if db["exists"] else []
    def create_playlist(self, name, description, privacy, video_ids):
        db = load(); db.update(exists=True, tracks=video_ids); store(db); return "PL1"
    def remove_playlist_items(self, playlist_id, items):
        db = load(); db["tracks"] = []; store(db)
    def add_playlist_items(self, playlist_id, video_ids, duplicates):
        db = load(); db["tracks"] += video_ids; store(db)
    def get_playlist(self, playlist_id, limit):
        db = load()
        if not db["exists"]: raise KeyError("Unable to find 'contents'")
        tracks = []
        for i in db["tracks"]:
            artist, title = db["songs"][i].split(" - ")
            tracks.append({"videoId": None if i in db["dead"] else i, "setVideoId": "s", "title": title,
                           "artists": [{"name": artist}], "duration_seconds": 5})
        count = len(tracks) + db["hidden"]
        if db["lose_page"]:  # ytmusicapi returns what it has when a page is lost
            db["lose_page"] -= 1; store(db); tracks = tracks[:db["lose_page"]]
        return {"trackCount": count, "tracks": tracks}
"""

FAKE_YTDLP = """#!{python}
import os, sys
template = sys.argv[sys.argv.index("-o") + 1]
if "FAIL" in sys.argv[-1]: sys.exit("video unavailable")
folder = next(a for a in sys.argv if a.startswith("home:")).removeprefix("home:")
path = folder + "/" + template.replace("%(ext)s", "mp3")
open(path, "w").write(sys.argv[-1])
print(path)
"""


class YTMusic(Service):
    name = "ytmusic"

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.db = tmp / "ytm.json"
        songs = {f"v{i}": label for i, label in enumerate(NAMES, 1)}
        self.db.write_text(
            json.dumps(
                {"songs": songs, "tracks": [], "exists": False, "dead": [], "hidden": 0, "lose_page": 0}
            )
        )
        (tmp / "pylib").mkdir()
        (tmp / "pylib" / "ytmusicapi.py").write_text(FAKE_YTMUSICAPI)
        monkeypatch.setenv("PYTHONPATH", str(tmp / "pylib"))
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

    def break_reads(self) -> None:
        self.set(lose_page=4)  # every read returns a different, incomplete list


@pytest.fixture
def subsonic(fake: tuple[FakeServer, str]) -> Subsonic:
    return Subsonic(fake[0])


@pytest.fixture(params=["subsonic", "jellyfin", "ytmusic"])
def service(
    request: pytest.FixtureRequest,
    fake: tuple[FakeServer, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Service:
    if request.param == "ytmusic":
        return YTMusic(tmp_path, monkeypatch)
    return (Subsonic if request.param == "subsonic" else Jellyfin)(fake[0])


@pytest.fixture(autouse=True)
def library(sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch) -> MusicConfig:
    """`Mix` = Alpha, Beta; all three services configured; a fake yt-dlp that writes its URL."""
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    monkeypatch.setenv("MUSICCTL_JELLYFIN_TOKEN", "tok")
    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0.0)
    (sandbox / "bin").mkdir()
    ytdlp = sandbox / "bin" / "yt-dlp"
    ytdlp.write_text(FAKE_YTDLP.format(python=sys.executable))
    executable(ytdlp)
    monkeypatch.setenv("PATH", str(sandbox / "bin"))
    path = sandbox / "config.toml"
    path.write_text(
        path.read_text()
        + f'\n[sinks.subsonic]\nurl = "{fake[1]}"\nuser = "me"\n[sinks.jellyfin]\nurl = "{fake[1]}"\nuser_id = "u"\n'
    )
    cfg = load_config(path)
    for stem in NAMES[:2]:
        add(cfg, stem)
    return cfg


def add(cfg: MusicConfig, stem: str) -> None:
    add_track(open_app(cfg).store, "Mix", TrackResult(cfg.tracks_dir / f"{stem}.mp3", stem, 1), pin=False)


def push(cfg: MusicConfig, service: Service) -> bool:
    return SINKS.get(service.name).refresh(cfg, ["Mix"], dry_run=False)


def mix(cfg: MusicConfig, name: str = "Mix") -> list[str]:
    return [e.filename.removesuffix(".mp3") for e in open_app(cfg).store.load(name)]


def cli(cfg: MusicConfig, *args: str) -> int:
    return main(["-c", str(cfg.path), *args])


def pulled(cfg: MusicConfig, service: Service, *flags: str) -> int:
    return cli(cfg, "pull", service.name, "Mix", *flags)


def ids(service: Service, *labels: str) -> list[str]:
    by_label = {label: i for i, label in service.songs.items()}
    return [by_label[label] for label in labels]


def test_pull_adds_remote_additions_and_pins_them(library: MusicConfig, service: Service) -> None:
    assert push(library, service)
    service.tracks = ids(service, *NAMES[:3], "Gamma - Three")  # added on the phone, twice
    assert pulled(library, service) == 0
    assert mix(library) == list(NAMES[:3])
    assert [p["file"] for p in load_manifest(library.state_dir)["Mix"]] == ["Gamma - Three.mp3"]
    assert pulled(library, service) == 0 and mix(library) == list(NAMES[:3])
    assert service.tracks == ids(service, *NAMES[:3], "Gamma - Three")  # pulling never writes there


def test_removals_need_the_flag_and_survive_an_earlier_pull(library: MusicConfig, service: Service) -> None:
    add(library, "Gamma - Three")
    assert push(library, service)
    service.tracks = ids(service, "Beta - Two", "Delta - Four")
    assert pulled(library, service) == 0
    assert mix(library) == [*NAMES[:3], "Delta - Four"]
    assert pulled(library, service, "--remove") == 0
    assert mix(library) == ["Beta - Two", "Delta - Four"]
    assert cli(library, "undo", "Mix") == 0
    assert mix(library) == [*NAMES[:3], "Delta - Four"]


def test_track_never_seen_remotely_is_not_a_removal(library: MusicConfig, service: Service) -> None:
    service.songs = {i: label for i, label in service.songs.items() if label != "Beta - Two"}
    assert not push(library, service)  # Beta was never matched
    add(library, "Gamma - Three")  # new here, not pushed yet
    assert pulled(library, service, "--remove") == 0
    assert mix(library) == list(NAMES[:3])


def test_without_base_state_nothing_is_removed(library: MusicConfig, service: Service) -> None:
    service.exists, service.tracks = True, ids(service, "Gamma - Three")
    assert pulled(library, service, "--remove") == 0
    assert mix(library) == list(NAMES[:3])


def test_local_removal_is_not_undone_by_a_pull(library: MusicConfig, service: Service) -> None:
    assert push(library, service)
    assert cli(library, "remove", "Mix", "1", "--no-refresh") == 0
    for _ in range(2):
        assert pulled(library, service) == 0
        assert mix(library) == ["Beta - Two"]


def test_removal_is_recognised_after_merging_duplicates(library: MusicConfig, subsonic: Subsonic) -> None:
    assert push(library, subsonic)
    old = next(p for p in library.tracks_dir.iterdir() if p.stem == "Alpha - One")
    kept = old.with_name(f"Other name{old.suffix}")
    old.rename(kept)
    record_merged(library.state_dir, {old.name: kept.name})
    index = library.playlists_dir / "Mix.m3u8"
    index.write_text(index.read_text(encoding="utf-8").replace(old.name, kept.name), encoding="utf-8")
    subsonic.tracks = ids(subsonic, "Beta - Two")
    assert pulled(library, subsonic, "--remove") == 0
    assert mix(library) == ["Beta - Two"]


def test_missing_or_partial_remote_playlist_changes_nothing(
    library: MusicConfig, service: Service, capsys: pytest.CaptureFixture[str]
) -> None:
    assert push(library, service)
    service.tracks = ids(service, "Gamma - Three", "Delta - Four", "Gamma - Three", "Delta - Four")
    before = {p: p.read_bytes() for p in library.state_dir.rglob("*") if p.is_file() and p.suffix == ".json"}
    service.exists = False
    assert pulled(library, service, "--remove") == 1
    service.exists = True
    service.break_reads()
    assert pulled(library, service, "--remove") == 1
    assert mix(library) == list(NAMES[:2])
    after = {p: p.read_bytes() for p in library.state_dir.rglob("*") if p.is_file() and p.suffix == ".json"}
    assert after == before


def test_one_unreadable_playlist_stops_the_whole_pull(library: MusicConfig, subsonic: Subsonic) -> None:
    assert push(library, subsonic)
    subsonic.tracks = ids(subsonic, *NAMES[:3])
    assert cli(library, "pull", "subsonic", "Mix", "Nowhere") == 1
    assert mix(library) == list(NAMES[:2]) and not open_app(library).store.exists("Nowhere")


def test_pull_creates_a_new_local_playlist_in_remote_order(library: MusicConfig, service: Service) -> None:
    assert push(library, service)
    open_app(library).store.delete("Mix")
    service.tracks = ids(service, "Delta - Four", "Alpha - One")
    assert cli(library, "pull", service.name, "mix") == 0
    assert [n.lower() for n in open_app(library).store.names()] == ["mix"]
    assert mix(library, open_app(library).store.names()[0]) == ["Delta - Four", "Alpha - One"]


def test_diff_and_dry_run_only_read(
    library: MusicConfig, service: Service, capsys: pytest.CaptureFixture[str]
) -> None:
    assert push(library, service)
    service.tracks = ids(service, "Beta - Two", "Gamma - Three")
    files = {p: p.read_bytes() for p in library.state_dir.rglob("*.json")}
    capsys.readouterr()
    assert cli(library, "--json", "diff", "Mix", "--remote", service.name) == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["shared"] == ["Beta - Two.mp3"] and data["removed_remotely"] == ["Alpha - One.mp3"]
    assert [t["file"] for t in data["only_remote"]] == ["Gamma - Three.mp3"] and data["removals_certain"]
    assert pulled(library, service, "--remove", "-n") == 0
    assert mix(library) == list(NAMES[:2])
    assert {p: p.read_bytes() for p in library.state_dir.rglob("*.json")} == files


def test_diff_needs_exactly_one_other_side(library: MusicConfig) -> None:
    assert cli(library, "diff", "Mix") == 2
    assert cli(library, "diff", "Mix", "Mix", "--remote", "subsonic") == 2
    assert cli(library, "diff", "Mix", "--remote", "nothing") == 2
    assert cli(library, "diff", "Missing", "--remote", "subsonic") == 2
    assert cli(library, "pull", "subsonic") == 2  # nothing pushed or pulled yet


def test_remote_stage_feeds_pipelines(library: MusicConfig, service: Service) -> None:
    assert push(library, service)
    service.tracks = ids(service, "Delta - Four", "Alpha - One")
    assert cli(library, f"remote {service.name} Mix | where artist:delta | add Copy") == 0
    assert mix(library, "Copy") == ["Delta - Four"]


def test_unfinished_push_is_no_evidence_of_removal(
    library: MusicConfig, subsonic: Subsonic, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert push(library, subsonic)
    monkeypatch.setattr("musicctl.sinks.subsonic.IDS_PER_REQUEST", 1)
    subsonic.drop_updates = True
    assert not push(library, subsonic)
    assert subsonic.tracks == ["s1"]  # cut off after the first chunk
    assert pulled(library, subsonic, "--remove") == 1
    assert pulled(library, subsonic, "--remove") == 1
    assert mix(library) == list(NAMES[:2])
    subsonic.drop_updates = False
    assert push(library, subsonic)
    subsonic.tracks = ["s2"]
    assert pulled(library, subsonic, "--remove") == 0
    assert mix(library) == ["Beta - Two"]


def test_newly_hidden_tracks_block_removals(library: MusicConfig, subsonic: Subsonic) -> None:
    assert push(library, subsonic)
    subsonic.tracks, subsonic.hidden = ["s1"], 1
    for _ in range(2):  # an earlier pull must not turn the doubt into proof
        assert pulled(library, subsonic, "--remove") == 1
        assert mix(library) == list(NAMES[:2])


def test_pull_leaves_the_pulled_service_alone_but_updates_others(
    library: MusicConfig, subsonic: Subsonic
) -> None:
    assert push(library, subsonic)
    path = library.path
    assert path is not None
    path.write_text(path.read_text().replace("[sinks.subsonic]", "[sinks.subsonic]\nenabled = true"))
    subsonic.tracks = ["s2", "s3"]  # Alpha removed, Gamma added; the removal is not applied
    assert cli(library, "pull", "subsonic") == 0
    assert subsonic.tracks == ["s2", "s3"]
    assert mix(library) == list(NAMES[:3])


def test_ytmusic_downloads_the_exact_video_and_pushes_it_back(
    library: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = YTMusic(tmp_path, monkeypatch)
    assert push(library, service)
    service.songs = {
        **service.songs,
        "vNew": "Epsilon - Five",
        "vFAIL": "Zeta - Six",
        "vOther": "Epsilon - Five",
    }
    service.tracks = [*service.tracks, "vNew", "vFAIL"]
    assert pulled(library, service) == 1  # one download failed, the other track is kept
    assert mix(library) == [*NAMES[:2], "Epsilon - Five"]
    url = "https://music.youtube.com/watch?v=vNew"
    assert (library.tracks_dir / "Epsilon - Five.mp3").read_text() == url
    assert load_base(library.state_dir, "ytmusic", "Mix").tracks["Epsilon - Five.mp3"] == "vNew"
    assert push(library, service)
    assert service.tracks == ["v1", "v2", "vNew"]


def test_ytmusic_dead_video_is_not_a_removal(
    library: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = YTMusic(tmp_path, monkeypatch)
    assert push(library, service)
    service.set(dead=["v1"])  # greyed out: no id, but still titled
    assert pulled(library, service, "--remove") == 0
    service.set(tracks=["v2"], hidden=1)  # no longer listed, only counted
    assert pulled(library, service, "--remove") == 1
    assert mix(library) == list(NAMES[:2])


def test_push_after_pull_updates_the_same_ytmusic_playlist(
    library: MusicConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = YTMusic(tmp_path, monkeypatch)
    service.set(exists=True, tracks=["v3"])  # made on the phone, never pushed from here
    assert pulled(library, service) == 0
    payloads: list[Any] = []
    real = spotdl_env.run_in_spotdl_env

    def spy(script: Path, *args: str, **kwargs: Any) -> Any:
        payloads.append(json.loads(Path(args[1]).read_text()))
        return real(script, *args, **kwargs)

    monkeypatch.setattr(spotdl_env, "run_in_spotdl_env", spy)
    assert push(library, service)
    assert payloads[0]["playlist_id"] == "PL1"


def test_jellyfin_playlists_are_read_page_by_page(
    library: MusicConfig, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jellyfin, "PAGE_SIZE", 2)
    service = Jellyfin(fake[0])
    service.exists, service.tracks = True, ["j1", "j2", "j3", "j4", "j1"]
    assert pulled(library, service) == 0
    assert mix(library) == list(NAMES)


@pytest.mark.parametrize("service", ["subsonic", "jellyfin"], indirect=True)
def test_deleted_server_ids_are_searched_again(library: MusicConfig, service: Service) -> None:
    assert push(library, service)
    first, *rest = service.songs.items()
    service.songs = {"rescanned": first[1], **dict(rest)}
    service.tracks = service.tracks[1:]
    assert push(library, service)
    assert service.tracks == ["rescanned", rest[0][0]]
    cache = json.loads((library.state_dir / f"{service.name}_ids.json").read_text())
    assert cache["Alpha - One.mp3"] == "rescanned"


def test_long_subsonic_playlist_is_sent_in_short_requests(library: MusicConfig, subsonic: Subsonic) -> None:
    extra = {f"{i:032d}": f"Artist{i:04d} - Song{i:04d}" for i in range(450)}
    subsonic.songs |= extra
    store = open_app(library).store
    tracks = [TrackResult(library.tracks_dir / f"{n}.mp3", n, 1) for n in extra.values()]
    store.save("Mix", [store.entry_for(t) for t in tracks])
    cache = remote_match.IdCache(library.state_dir, "subsonic")
    cache.ids = {f"{n}.mp3": i for i, n in extra.items()}
    cache.save()
    assert push(library, subsonic)
    assert subsonic.tracks == list(extra)
    sent = [
        r[2] for r in subsonic.server.requests if r[1] in ("/rest/createPlaylist", "/rest/updatePlaylist")
    ]
    assert len(sent) == 5
    assert max(len(q.get("songId", []) + q.get("songIdToAdd", [])) for q in sent) == 100
