"""One test per bug found in the 2026-12 audit; each failed before its fix."""

from __future__ import annotations

import io
import json
import logging
import os
import socket
import sqlite3
import stat
import sys
import threading
import venv
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import ID3

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.core import jobs
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.fsutil import atomic_write_text
from musicctl.core.manifest import load_manifest, pin_track
from musicctl.core.merged import record_merged
from musicctl.core.models import PlaylistEntry, TrackResult
from musicctl.core.snapshots import Snapshots
from musicctl.download.local import find_existing_in_tracks
from musicctl.errors import MusicctlError, UsageError
from musicctl.formats.m3u import M3U
from musicctl.health import CHECKS
from musicctl.health.duplicates import duplicate_key
from musicctl.history import HISTORY, Play
from musicctl.history import lastfm as lastfm_mod
from musicctl.history.scrobble import save_cursors, scrobble
from musicctl.inputs.batch import load_batch_file
from musicctl.language.parser import parse
from musicctl.language.syntax import Source
from musicctl.lyrics import fix as lyrics_fix
from musicctl.lyrics.sources import LYRIC_SOURCES
from musicctl.ops.edit import add_track
from musicctl.ops.transform import insert_entries
from musicctl.query.stages import Run, execute
from musicctl.query.text import parse_tracks
from musicctl.search import SearchIndex
from musicctl.services import song_videos, ytm_push
from musicctl.services import ytmusic as ytm
from musicctl.sinks import http
from musicctl.sinks.base import SINKS
from musicctl.smart.context import EvalContext
from musicctl.smart.engine import evaluate
from musicctl.smart.rules import parse_rule
from musicctl.smart.tags import Tags
from musicctl.sources.base import SOURCES, FetchRequest, RemoteTrack
from musicctl.sources.spotify import auth as spotify_auth
from musicctl.sources.spotify import download as spotify_download
from musicctl.sources.spotify import fetch as spotify_fetch
from musicctl.sources.spotify import spotdl_cli
from musicctl.sources.spotify.spotdl_cli import SECRET_VARIABLE
from musicctl.sync.engine import SyncEngine, SyncOptions
from musicctl.tagging import GENRE_PROVIDERS
from musicctl.tagging import genres as genres_mod
from tests.conftest import executable
from tests.fakes import FakeServer
from tests.test_server_sinks import jellyfin_items, ok
from tests.test_smart import FakeHistory
from tests.test_sync_engine import FakeSource, files, remote, run


def extend(sandbox: Path, extra: str) -> MusicConfig:
    path = sandbox / "config.toml"
    path.write_text(path.read_text() + extra, encoding="utf-8")
    return load_config(path)


def make(cfg: MusicConfig, name: str, *stems: str, pin: bool = False) -> None:
    store = open_app(cfg).store
    for stem in stems:
        add_track(store, name, TrackResult(cfg.tracks_dir / f"{stem}.mp3", stem, 1), pin=pin)


def test_syncing_selected_playlists_never_deletes_the_others(cfg: MusicConfig) -> None:
    """A full sync still removes it."""
    both = [remote("One", "Alpha", "Keep", 1), remote("Two", "Beta", "Other", 1)]
    run(cfg, FakeSource(both))
    app = open_app(cfg)
    request = FetchRequest(queries=("https://example/pl/Other",))
    SyncEngine(cfg, app.store, app.sinks, FakeSource(both[1:])).run(
        request, SyncOptions(remove_deleted_playlists=True)
    )
    assert open_app(cfg).store.names() == ["Keep", "Other"]
    run(cfg, FakeSource(both[1:]), remove_deleted_playlists=True)
    assert open_app(cfg).store.names() == ["Other"]


def test_failed_spotify_query_aborts_removal(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def boom(*args: object, **kwargs: object) -> object:
        raise MusicctlError("network down")

    monkeypatch.setattr(spotify_fetch, "run_json_helper", boom)
    monkeypatch.setattr(
        spotify_fetch,
        "fetch_with_spotdl_save",
        lambda *a: [{"name": "One", "artist": "Alpha", "song_id": "x"}],
    )

    class Spotify(FakeSource):
        def fetch(self, cfg: MusicConfig, request: FetchRequest, workdir: Path) -> list[RemoteTrack]:
            return spotify_fetch.fetch_all("spotdl", cfg, request, workdir)

    run(cfg, FakeSource([remote("Two", "Beta", "Public", 1)]))
    cfg = extend(
        cfg.tracks_dir.parent, '\n[spotify]\nqueries = ["https://open.spotify.com/playlist/abc", "saved"]\n'
    )
    run(cfg, Spotify([]), remove_deleted_playlists=True)
    assert "Public" in open_app(cfg).store.names()


def test_deleted_playlist_can_be_undone(cfg: MusicConfig) -> None:
    make(cfg, "Mix", "Alpha - One")
    store = open_app(cfg).store
    store.delete("Mix")
    assert main(["-c", str(cfg.tracks_dir.parent / "config.toml"), "undo", "--no-refresh"]) == 0
    assert files(cfg, "Mix") == ["Alpha - One.mp3"]


def test_undo_dry_run_keeps_the_snapshot(cfg: MusicConfig) -> None:
    make(cfg, "Mix", "Alpha - One", "Beta - Two")
    before = len(Snapshots(cfg.state_dir).list("Mix"))
    main(["-c", str(cfg.tracks_dir.parent / "config.toml"), "-n", "undo", "Mix"])
    assert len(Snapshots(cfg.state_dir).list("Mix")) == before == 2


def test_device_sink_refuses_to_prune_the_master_library(sandbox: Path) -> None:
    cfg = extend(sandbox, f'\n[sinks.device]\nenabled = true\ndir = "{sandbox.as_posix()}"\n')
    assert SINKS.get("device").refresh(cfg, [], dry_run=False) is False
    assert len(list(cfg.tracks_dir.iterdir())) == 4


def test_doctor_does_not_fix_anything_when_tracks_dir_is_missing(cfg: MusicConfig) -> None:
    make(cfg, "Mix", "Alpha - One", pin=True)
    cfg.tracks_dir.rename(cfg.tracks_dir.with_name("unmounted"))
    app = open_app(cfg)
    for check in ("playlist-entries", "pins"):
        assert not [f for f in CHECKS.get(check).run(app) if f.fixable]
    assert CHECKS.get("playlist-entries").run(app)[0].severity == "error"


def test_smart_refresh_refuses_to_empty_playlists_when_tracks_dir_is_missing(cfg: MusicConfig) -> None:
    sandbox = cfg.tracks_dir.parent
    cfg = extend(sandbox, '\n[smart."All"]\nsort = "artist"\n')
    argv = ["-c", str(sandbox / "config.toml"), "smart", "refresh", "--no-refresh"]
    assert main(argv) == 0 and len(files(cfg, "All")) == 4
    cfg.tracks_dir.rename(sandbox / "unmounted")
    assert main(argv) != 0
    assert len(files(cfg, "All")) == 4


def test_smart_duration_rules_read_the_real_length(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    lengths = {
        "Alpha - One.mp3": 100,
        "Beta - Two.mp3": 300,
        "Gamma - Three.mp3": 200,
        "Delta - Four.mp3": 400,
    }
    monkeypatch.setattr("musicctl.smart.tags.read_tags", lambda p: Tags(duration=lengths[p.name]))
    ctx = EvalContext(cfg, open_app(cfg).store)
    long = evaluate(parse_rule("Long", {"duration_min": 250, "sort": "duration"}), ctx)
    assert [c.duration for c in long] == [300, 400]
    assert [c.filename for c in evaluate(parse_rule("S", {"duration_max": 150}), ctx)] == ["Alpha - One.mp3"]


class DownSource:
    name = "down"
    provides_words = False
    min_interval = 0.0
    fail = True

    def configured(self, cfg: MusicConfig) -> bool:
        return True

    def fetch(self, query: object) -> object:
        raise MusicctlError("offline")

    def artist_genres(self, cfg: MusicConfig, artist: str) -> list[str]:
        if self.fail:
            raise MusicctlError("offline")
        return ["rock"]


def test_offline_lyrics_lookup_is_retried_next_run(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(LYRIC_SOURCES._items, "down", DownSource())
    options = lyrics_fix.FixOptions(line_sources=("down",), word_sources=("down",))
    lyrics_fix.fix(cfg, [cfg.tracks_dir / "Alpha - One.mp3"], options)
    for name in ("lyrics_line_misses", "lyrics_word_misses"):
        assert json.loads((cfg.state_dir / f"{name}.json").read_text()) == {}


def test_offline_genre_lookup_is_retried_next_run(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    source = DownSource()
    monkeypatch.setitem(GENRE_PROVIDERS._items, "down", source)
    track = cfg.tracks_dir / "Alpha - One.mp3"
    track.write_bytes(b"")
    ID3().save(track)
    assert genres_mod.tag_genres(cfg, ["down"], files=[track]).tagged == 0
    source.fail = False
    assert genres_mod.tag_genres(cfg, ["down"], files=[track]).tagged == 1


def test_new_scrobble_target_gets_the_full_history(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    plays = [Play(datetime(2026, 11, d, tzinfo=UTC), "A", f"T{d}") for d in (1, 2, 3)]

    class Local:
        def plays(self, cfg: MusicConfig, since: datetime | None = None) -> list[Play]:
            return [p for p in plays if since is None or p.played_at > since]

    class Target:
        def __init__(self, name: str) -> None:
            self.name, self.got = name, []

        def submit(self, cfg: MusicConfig, plays: list[Play]) -> int:
            self.got += [p.title for p in plays]
            return len(plays)

    old, new = Target("listenbrainz"), Target("lastfm")
    for name, item in (("src", Local()), ("listenbrainz", old), ("lastfm", new)):
        monkeypatch.setitem(HISTORY._items, name, item)
    cfg.state_dir.mkdir()
    save_cursors(cfg, {"listenbrainz": plays[1].played_at})
    scrobble(cfg, ["listenbrainz", "lastfm"], source="src")
    assert (old.got, new.got) == (["T3"], ["T1", "T2", "T3"])


def test_server_sinks_push_every_playlist_even_when_one_is_incomplete(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    monkeypatch.setenv("MUSICCTL_JELLYFIN_TOKEN", "tok")
    cfg = extend(
        sandbox,
        f'\n[sinks.subsonic]\nurl = "{url}"\nuser = "me"\n[sinks.jellyfin]\nurl = "{url}"\nuser_id = "u"\n',
    )
    make(cfg, "Partial", "Gamma - Three")
    make(cfg, "Whole", "Alpha - One")
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={})
    server.routes[("GET", "/rest/search3")] = ok(
        searchResult3={"song": [{"id": "s1", "title": "One", "artist": "Alpha"}]}
    )
    server.routes[("GET", "/rest/createPlaylist")] = ok()
    server.routes[("GET", "/Items")] = jellyfin_items([])
    for sink in ("subsonic", "jellyfin"):
        assert SINKS.get(sink).refresh(cfg, ["Partial", "Whole"], dry_run=False) is False
    assert len([r for r in server.requests if r[1] == "/rest/createPlaylist"]) == 2
    assert len([r for r in server.requests if r[1] == "/Playlists"]) == 2


def test_jellyfin_splits_long_id_lists(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from musicctl.sinks.jellyfin import JellyfinClient

    server, url = fake
    server.routes[("GET", "/Playlists/p/Items")] = {
        "Items": [{"PlaylistItemId": f"e{i:031d}"} for i in range(450)]
    }
    ids = [f"i{i:031d}" for i in range(450)]
    JellyfinClient(url, "u", "t").replace_items("p", ids)
    posts = [r[2]["Ids"][0].split(",") for r in server.requests if r[0] == "POST"]
    assert [i for chunk in posts for i in chunk] == ids
    assert max(len(chunk) for chunk in posts) <= 200
    assert len([r for r in server.requests if r[0] == "DELETE"]) == len(posts)


def test_title_must_match_as_a_whole_not_as_a_substring(tmp_path: Path) -> None:
    for stem in ("Alpha - Let It Go", "Beta - One (Official Audio)", "Gamma, Delta - Two", "eps_three_song"):
        (tmp_path / f"{stem}.mp3").touch()
    assert find_existing_in_tracks(tmp_path, "Alpha", "Go") is None
    assert find_existing_in_tracks(tmp_path, "Alpha", "Let it go") is not None
    assert find_existing_in_tracks(tmp_path, "Beta", "One") is not None
    assert find_existing_in_tracks(tmp_path, "Gamma", "Two (feat. Delta)") is not None
    assert find_existing_in_tracks(tmp_path, "Delta", "Two") is not None


def test_adding_a_file_from_outside_copies_it_into_the_library(cfg: MusicConfig, tmp_path: Path) -> None:
    outside = tmp_path / "Downloads" / "Zeta - New.mp3"
    outside.parent.mkdir()
    outside.write_bytes(b"audio")
    config = str(cfg.tracks_dir.parent / "config.toml")
    assert main(["-c", config, "-n", "add", str(outside), "-p", "Mix"]) == 0
    assert not (cfg.tracks_dir / outside.name).exists()
    assert main(["-c", config, "add", str(outside), "-p", "Mix", "--no-refresh"]) == 0
    assert (cfg.tracks_dir / outside.name).read_bytes() == b"audio"
    assert open_app(cfg).store.load("Mix")[0].path_str == "../Tracks/Zeta - New.mp3"
    clash = tmp_path / "Other" / "Zeta - New.mp3"
    clash.parent.mkdir()
    clash.write_bytes(b"different song")
    assert main(["-c", config, "add", str(clash), "-p", "Mix", "--no-refresh"]) != 0
    assert (cfg.tracks_dir / outside.name).read_bytes() == b"audio"


def test_m3u_survives_line_breaks_in_labels_and_hash_names(cfg: MusicConfig) -> None:
    entries = [PlaylistEntry(5, "A\nB - C\u2028D", "../Tracks/A\u2028B.mp3")]
    [entry] = M3U.loads(M3U.dumps(entries))
    assert (entry.label, entry.path_str) == ("A B - C D", "../Tracks/A\u2028B.mp3")
    hashed = [PlaylistEntry(5, "Garbage - #1 Crush", "#1 Crush.mp3")]
    assert [e.filename for e in M3U.loads(M3U.dumps(hashed))] == ["#1 Crush.mp3"]


def test_import_accepts_a_byte_order_mark(cfg: MusicConfig, tmp_path: Path) -> None:
    source = tmp_path / "win.m3u8"
    source.write_text("\ufeff#EXTM3U\n#EXTINF:1,Alpha - One\nAlpha - One.mp3\n", encoding="utf-8")
    config = str(cfg.tracks_dir.parent / "config.toml")
    assert main(["-c", config, "import", str(source), "--no-download", "--no-refresh"]) == 0
    assert files(cfg, "win") == ["Alpha - One.mp3"]


def test_pins_of_a_merged_block_keep_their_order_after_sync(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([remote("Four", "Delta", "Mix", 1)]))
    block = [
        PlaylistEntry(1, s, f"../Tracks/{s}.mp3") for s in ("Alpha - One", "Beta - Two", "Gamma - Three")
    ]
    insert_entries(open_app(cfg).store, "Mix", block, position="start")
    expected = files(cfg, "Mix")
    run(cfg, FakeSource([remote("Four", "Delta", "Mix", 1)]))
    assert files(cfg, "Mix") == expected


@pytest.mark.parametrize(
    "table", [{"year_min": "2000"}, {"title": "("}, {"limit": True}, {"artist": 5}, {"never_played": "no"}]
)
def test_bad_smart_rule_values_are_usage_errors(table: dict[str, Any]) -> None:
    with pytest.raises(MusicctlError, match="Mix"):
        parse_rule("Mix", table)


def test_unknown_names_are_reported_without_a_traceback(sandbox: Path) -> None:
    extend(sandbox, '\n[history]\nsource = "nope"\n')
    config = str(sandbox / "config.toml")
    assert main(["-c", config, "stats"]) == 2
    assert main(["-c", config, "doctor", "--only", "typo"]) == 2


def test_config_init_example_ships_inside_the_package() -> None:
    import musicctl
    from musicctl.commands.config_cmd import EXAMPLE

    assert EXAMPLE.is_file()
    assert EXAMPLE.is_relative_to(Path(musicctl.__file__).parent)


def test_client_secret_is_never_logged_nor_in_the_list_of_processes(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Every user of the computer can read the arguments of a program, but not its environment."""
    cfg = extend(sandbox, '\n[spotify]\nclient_id = "id"\nclient_secret = "hunter2"\n')

    class Done:
        returncode, stdout, stderr = 0, "", ""

    started: list[tuple[list[str], str]] = []

    def start(cmd: list[str], env: dict[str, str] | None = None, **_: object) -> Done:
        started.append((cmd, (env or {})[SECRET_VARIABLE]))
        return Done()

    monkeypatch.setattr(spotdl_cli, "resolve_spotdl_python", lambda _: "python-of-spotdl")
    monkeypatch.setattr(jobs, "run", start)
    with caplog.at_level(logging.DEBUG, "musicctl"):
        spotify_download._spotdl_download("spotdl", cfg, ["u"], sandbox / "x")
        spotify_fetch.fetch_with_spotdl_save("spotdl", cfg, "saved", sandbox / "y")
        spotify_auth.run_auth("spotdl", cfg)
    assert "hunter2" not in caplog.text
    assert [given for _cmd, given in started] == ["hunter2"] * 3
    assert all(cmd[0] == "python-of-spotdl" and "hunter2" not in " ".join(cmd) for cmd, _given in started)


def test_spotdl_gets_no_folder_whose_dots_it_would_remove(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(sandbox / "config.toml")
    calls: list[tuple[list[str], dict[str, object]]] = []

    class Done:
        returncode = 0

    def run(cmd: list[str], **options: object) -> Done:
        calls.append((cmd, options))
        Path(cmd[cmd.index("--m3u") + 1]).write_text("#EXTM3U\nA - B.mp3\n")
        return Done()

    monkeypatch.setattr(jobs, "run", run)
    track = RemoteTrack("1", "u", "B", ("A",), 1, "P", "p", 1)
    assert spotify_download.download_tracks("spotdl", cfg, [track], sandbox) == [cfg.tracks_dir / "A - B.mp3"]
    cmd, options = calls[0]
    assert "/" not in cmd[cmd.index("--output") + 1] and options["cwd"] == cfg.tracks_dir


def test_large_youtube_push_does_not_use_the_command_line(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = load_config(sandbox / "config.toml")
    auth = ytm.auth_file(cfg)
    auth.parent.mkdir(parents=True)
    auth.write_text("{}")
    seen: dict[str, Any] = {}

    def helper(script: Path, *args: str, **kwargs: object) -> dict[str, Any]:
        seen["longest"] = max(map(len, args))
        return {"playlist_id": "P", "refused": [], "stayed": 0, "remote": None}

    def search(script: Path, file: str, **kwargs: object) -> list[Any]:
        texts = json.loads(Path(file).read_text(encoding="utf-8"))
        return [[{"id": "v", "title": "أغنية " * 5, "artists": ["فنان"], "seconds": 1, "album": None}]] * len(
            texts
        )

    monkeypatch.setattr(ytm_push, "run_json_helper", helper)
    monkeypatch.setattr(song_videos, "run_json_helper", search)
    entries = [PlaylistEntry(1, "فنان - " + "أغنية " * 5, f"../Tracks/{i}.mp3") for i in range(2000)]
    done = ytm_push.push_playlist(cfg, "Big", entries)
    assert (len(done.songs), done.missing) == (2000, [])
    assert seen["longest"] < 4096


def test_lastfm_scrobbles_travel_in_the_request_body(
    cfg: MusicConfig, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_LASTFM_API_KEY", "key")
    monkeypatch.setenv("MUSICCTL_LASTFM_API_SECRET", "secret")
    monkeypatch.setattr(lastfm_mod, "API", url + "/2.0/")
    cfg.state_dir.mkdir()
    lastfm_mod.session_path(cfg).write_text('{"key": "sk1"}')
    server.routes[("POST", "/2.0/")] = {"scrobbles": {"@attr": {"accepted": 1}}}
    lastfm_mod.LastFM().submit(cfg, [Play(datetime(2026, 1, 1, tzinfo=UTC), "Alpha", "One")])
    _method, _path, query, body = server.requests[-1]
    assert query == {} and body["sk"] == ["sk1"] and body["artist[0]"] == ["Alpha"]


def test_youtube_login_file_is_private_even_when_login_fails(tmp_path: Path) -> None:
    """A login that fails must not replace a working one."""
    import subprocess
    import sys

    from musicctl.helpers import HELPERS_DIR

    stub = tmp_path / "stub" / "ytmusicapi"
    stub.mkdir(parents=True)
    (stub / "__init__.py").write_text(
        "def setup(filepath, headers_raw):\n    open(filepath, 'w').write('{\"cookie\": \"session=1\"}')\n"
    )
    (stub / "exceptions.py").write_text("class YTMusicUserError(Exception): pass\n")
    headers = tmp_path / "headers.txt"
    headers.write_text("cookie: session=1\n")
    out = tmp_path / "auth.json"
    out.write_text("previous good login")
    proc = subprocess.run(
        [sys.executable, str(HELPERS_DIR / "ytm_auth.py"), str(out), str(headers)],
        env={**os.environ, "PYTHONPATH": str(stub.parent)},
        capture_output=True,
        text=True,
        umask=0o022,
    )
    assert proc.returncode != 0 and "SAPISID" in proc.stderr
    assert out.read_text() == "previous good login"
    leftovers = [p for p in tmp_path.iterdir() if p.name.startswith("auth.json") and p != out]
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in leftovers)


def test_pin_track_still_replaces_an_existing_pin(cfg: MusicConfig) -> None:
    for position in ("start", "end"):
        pin_track(cfg.state_dir, "Mix", "a.mp3", "a", 1, position)
    assert [p["position"] for p in load_manifest(cfg.state_dir)["Mix"]] == ["end"]


def cli(cfg: MusicConfig, *argv: str) -> int:
    return main(["-c", str(cfg.path), *argv])


def install_on_windows(interpreter: Path, target: Path) -> None:
    """Only an `.exe` is an interpreter there: a Python of its own, which begins with the script `interpreter`."""
    home = interpreter.with_name("spotdl-env")
    venv.create(home)
    python = home / "Scripts" / "python.exe"
    packages = home / "Lib/site-packages"
    (packages / "begin.pth").write_text("import begin_with_the_script\n")
    (packages / "begin_with_the_script.py").write_text(
        f"import os, runpy, sys\n"
        f"sys.argv = [{str(interpreter)!r}, *sys.orig_argv[1:]]\n"
        f"try:\n    runpy.run_path({str(interpreter)!r}, run_name='__main__')\n"
        f"    code = 0\n"
        f"except SystemExit as end:\n    code = end.code or 0\n"
        f"sys.stdout.flush()\n"
        f"os._exit(code)\n"
    )
    target.with_suffix(".cmd").write_text(f'@"{python}" spotdl %*\n')


@pytest.fixture
def spotdl(tmp_path: Path) -> Any:
    """
    Installs a fake `spotdl` and returns a function that sets what it answers.

    Helper scripts run with the interpreter named in spotdl's shebang, so that is faked too; it
    runs the real helper against stub `spotapi`/`ytmusicapi` modules when `modules` is given.
    """

    def install(helper: Any = (), saved: Any = (), modules: dict[str, str] | None = None) -> None:
        stubs = tmp_path / "stubs"
        stubs.mkdir(exist_ok=True)
        for name, code in (modules or {}).items():
            (stubs / f"{name}.py").write_text(code)
        interpreter = tmp_path / "fakepython"
        interpreter.write_text(
            f"""#!{sys.executable}
import json, os, runpy, sys
sys.path.insert(0, {str(stubs)!r})
if sys.argv[1].endswith(".py") and os.listdir({str(stubs)!r}):
    sys.argv = sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
elif sys.argv[1].endswith(".py"):
    print({json.dumps(helper)!r})
elif sys.argv[2] == "save":
    open(sys.argv[sys.argv.index("--save-file") + 1], "w").write({json.dumps(saved)!r})
else:
    print("Processing query: x")
    sys.exit(1)
"""
        )
        target = Path(os.environ["HOME"]) / ".local/bin/spotdl"
        target.parent.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            install_on_windows(interpreter, target)
            return
        target.write_text(f"#!{interpreter}\n")
        executable(interpreter)
        executable(target)

    return install


def test_pinned_audio_survives_removal_of_its_remote_playlist(cfg: MusicConfig) -> None:
    both = [remote("One", "Alpha", "Gone", 1), remote("Two", "Beta", "Stays", 1)]
    run(cfg, FakeSource(both))
    make(cfg, "Gone", "Gamma - Three", pin=True)
    run(cfg, FakeSource(both[1:]), remove_deleted_playlists=True, prune_orphans=True)
    assert sorted(p.name for p in cfg.tracks_dir.iterdir()) == ["Beta - Two.mp3", "Gamma - Three.mp3"]


def test_leftover_pins_of_a_rewritten_playlist_do_not_stop_pruning(cfg: MusicConfig) -> None:
    make(cfg, "Monday Recommendation", "Gamma - Three", pin=True)
    open_app(cfg).store.save("Monday Recommendation", [])
    run(cfg, FakeSource([remote("One", "Alpha", "Mix", 1)]), prune_orphans=True)
    assert [p.name for p in cfg.tracks_dir.iterdir()] == ["Alpha - One.mp3"]


def test_playlists_with_the_same_file_name_do_not_overwrite_each_other(cfg: MusicConfig) -> None:
    run(cfg, FakeSource([remote("One", "Alpha", "Rock/Pop", 1), remote("Two", "Beta", "Rock?Pop", 1)]))
    assert files(cfg, "Rock_Pop") == ["Alpha - One.mp3"]
    assert files(cfg, "Rock_Pop (2)") == ["Beta - Two.mp3"]


SPOTAPI = """
class _Response:
    response = {profile}
class _Client:
    def get(self, url, headers): return _Response
class _Base:
    access_token, client = "", _Client()
    def get_session(self): pass
class PublicPlaylist:
    base = _Base()
    def __init__(self, pid): self.pid = pid
    def get_playlist_info(self): return {{"data": {{"playlistV2": {{"name": self.pid}}}}}}
    def paginate_playlist(self):
        track = {{"__typename": "Track", "uri": "spotify:track:1", "name": "One",
                 "artists": {{"items": [{{"profile": {{"name": "Alpha"}}}}]}}}}
        yield {{"items": [] if self.pid in {empty} else [{{"itemV2": {{"data": track}}}}]}}
"""


def sync_spotify(cfg: MusicConfig, *queries: str) -> None:
    raw = {**cfg.raw, "spotify": {"queries": list(queries)}}
    app = open_app(replace(cfg, raw=raw))
    SyncEngine(app.cfg, app.store, app.sinks, SOURCES.get("spotify")).run(
        FetchRequest(), SyncOptions(remove_deleted_playlists=True)
    )


def test_playlist_that_came_back_empty_is_kept(cfg: MusicConfig, spotdl: Any) -> None:
    """The second time it is still remembered as synced."""
    urls = [f"https://open.spotify.com/playlist/{name}" for name in ("Full", "Emptied", "Deleted")]
    spotdl(modules={"spotapi": SPOTAPI.format(profile={}, empty=())})
    sync_spotify(cfg, *urls)
    assert open_app(cfg).store.names() == ["Deleted", "Emptied", "Full"]
    spotdl(modules={"spotapi": SPOTAPI.format(profile={}, empty=("Emptied",))})
    for _ in range(2):
        sync_spotify(cfg, *urls[:2])
        assert files(cfg, "Emptied") == ["Alpha - One.mp3"]
    assert open_app(cfg).store.names() == ["Emptied", "Full"]
    spotdl(modules={"spotapi": SPOTAPI.format(profile={}, empty=())})
    sync_spotify(cfg, urls[0])
    assert open_app(cfg).store.names() == ["Full"]


def test_profile_without_playlists_removes_nothing(cfg: MusicConfig, spotdl: Any) -> None:
    profile, full = "https://open.spotify.com/user/me", "https://open.spotify.com/playlist/Full"
    listed = {"public_playlists": [{"name": "Mine", "uri": "spotify:playlist:Mine"}]}
    spotdl(modules={"spotapi": SPOTAPI.format(profile=listed, empty=())})
    sync_spotify(cfg, profile, full)
    spotdl(modules={"spotapi": SPOTAPI.format(profile={"error": "unavailable"}, empty=())})
    sync_spotify(cfg, profile, full)
    assert open_app(cfg).store.names() == ["Full", "Mine"]


def test_ytmusic_playlist_that_came_back_empty_is_reported(cfg: MusicConfig, spotdl: Any) -> None:
    api = "class YTMusic:\n    def get_playlist(self, pid, limit): return {'title': 'Emptied', 'tracks': []}"
    spotdl(modules={"ytmusicapi": api})
    request = FetchRequest(queries=("PL1",))
    assert SOURCES.get("ytmusic").fetch(cfg, request, cfg.state_dir) == []
    assert request.empty == ["Emptied"]


RECS = [
    {
        "artist": a,
        "title": t,
        "video_id": "abcdefghijk",
        "url": "https://music.youtube.com/watch?v=abcdefghijk",
        "seed": "s",
    }
    for a, t in (("Alpha", "One"), ("Beta", "Two"))
]


@pytest.mark.parametrize("existing", [["Alpha - One", "Beta - Two"], []])
def test_recommend_overwrite_without_any_download_changes_nothing(
    cfg: MusicConfig, spotdl: Any, existing: list[str]
) -> None:
    spotdl([{**RECS[0], "artist": "New", "title": "Song"}])
    make(cfg, "Recs", *existing)
    before = open_app(cfg).store.names()
    assert cli(cfg, "recommend", "--genre", "g", "--save", "Recs", "--overwrite") == 1
    assert files(cfg, "Recs") == [f"{e}.mp3" for e in existing]
    assert open_app(cfg).store.names() == before


def test_undo_after_recommend_overwrite_restores_the_old_tracks(cfg: MusicConfig, spotdl: Any) -> None:
    spotdl(RECS)
    make(cfg, "Recs", "Gamma - Three")
    argv = ["recommend", "--genre", "g", "--include-known", "--save", "Recs", "--overwrite"]
    assert cli(cfg, *argv) == 0
    assert files(cfg, "Recs") == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert cli(cfg, "undo", "Recs") == 0
    assert files(cfg, "Recs") == ["Gamma - Three.mp3"]


def test_import_replace_with_nothing_resolved_keeps_the_playlist(cfg: MusicConfig, tmp_path: Path) -> None:
    make(cfg, "Liked", "Alpha - One", "Beta - Two")
    (tmp_path / "list.csv").write_text("artist,title\nNobody,Nothing\n")
    argv = ["import", str(tmp_path / "list.csv"), "-p", "Liked", "--replace", "--no-download"]
    assert cli(cfg, *argv) == 1
    assert files(cfg, "Liked") == ["Alpha - One.mp3", "Beta - Two.mp3"]


def test_exporting_no_tracks_keeps_the_existing_file(cfg: MusicConfig, tmp_path: Path) -> None:
    make(cfg, "Liked", "Alpha - One")
    out = tmp_path / "out.m3u8"
    assert cli(cfg, f"list Liked | export {out}") == 0
    before = out.read_text()
    assert cli(cfg, f"list Liked | where artist:nobody | export {out}") == 1
    assert out.read_text() == before


class PartlyFailingSource(FakeSource):
    def download(
        self, cfg: MusicConfig, tracks: list[RemoteTrack], workdir: Path, progress: Any = None
    ) -> list[Path]:
        return super().download(cfg, [t for t in tracks if t.title != "Home"], workdir, progress)


def test_failed_download_is_not_replaced_by_a_longer_title(cfg: MusicConfig) -> None:
    tracks = [remote("Home", "Zeta", "Mix", 1), remote("Home Again", "Zeta", "Mix", 2)]
    report: Any = run(cfg, PartlyFailingSource(tracks))
    assert files(cfg, "Mix") == ["Zeta - Home Again.mp3"]
    assert report.failed_downloads == 1


@pytest.mark.parametrize(
    ("in_library", "artist", "title"),
    [
        ("Taylor Swift - All Too Well", "Taylor Swift", "All Too Well (10 Minute Version)"),
        ("Zed - Song", "Zed", "Song (2004 Remix)"),
        ("Zed - Song", "Zed", "Song ft. Guest (Acoustic)"),
        ("Nick Drake - Day Is Done", "Drake", "Day Is Done"),
        ("Zed - Intro", "!!!", "Intro"),
        ("Alpha - Song", "Alpha, Beta", "Song"),
    ],
)
def test_other_recordings_are_not_reused(cfg: MusicConfig, in_library: str, artist: str, title: str) -> None:
    (cfg.tracks_dir / f"{in_library}.mp3").write_bytes(b"x")
    assert find_existing_in_tracks(cfg.tracks_dir, artist, title) is None


@pytest.mark.parametrize(
    ("in_library", "artist", "title"),
    [
        ("Zed - Song", "Zed", "Song (Official Audio) ft. Guest"),
        ("Zed - Song (2011 Remaster)", "Zed", "Song"),
        ("Beatles - Help!", "The Beatles", "Help!"),
        ("The Beatles - Help!", "Beatles", "Help!"),
        ("Duo & Co, Guest - Song (feat. Guest) - Guest Remix", "Duo & Co", "Song - Guest Remix"),
        ("Alpha, Beta - Song", "Beta & Alpha", "Song"),
        ("ACDC, Guest - Song", "AC/DC", "Song"),
        ("Zed x Guest - Song", "Zed", "Song"),
        ("!!!, Guest - Intro", "!!!", "Intro"),
        ("Channel - Zed - Song", "Zed", "Song"),
        ("Zed - Song (feat. Alpha & Beta)", "Beta", "Song"),
        ("AuRa, Guest - Song", "Au/Ra", "Song"),
        ("Axwell Ingrosso, Axwell - Song", "Axwell /\\ Ingrosso", "Song"),
    ],
)
def test_the_same_recording_is_reused(cfg: MusicConfig, in_library: str, artist: str, title: str) -> None:
    (cfg.tracks_dir / f"{in_library}.mp3").write_bytes(b"x")
    found = find_existing_in_tracks(cfg.tracks_dir, artist, title)
    assert found is not None and found.stem == in_library


def test_different_songs_featuring_someone_are_not_duplicates() -> None:
    assert duplicate_key("A ft. B - X") != duplicate_key("A ft. C - Y")
    assert duplicate_key("A - X (1)") == duplicate_key("A - X (Official Audio)")


def test_undo_and_redo_of_remove_include_the_pin(cfg: MusicConfig) -> None:
    """The second `undo` takes back the first."""
    mix = [remote("One", "Alpha", "Mix", 1)]
    run(cfg, FakeSource(mix))
    make(cfg, "Mix", "Gamma - Three", pin=True)
    for argv in (["remove", "-p", "Mix", "--", "Gamma"], ["undo", "Mix"]):
        assert cli(cfg, *argv) == 0
    pinned = load_manifest(cfg.state_dir)
    assert [p["file"] for p in pinned["Mix"]] == ["Gamma - Three.mp3"]
    assert cli(cfg, "undo", "Mix") == 0
    assert load_manifest(cfg.state_dir) == {}
    assert cli(cfg, "undo", "Mix") == 0
    assert load_manifest(cfg.state_dir) == pinned
    run(cfg, FakeSource(mix))
    assert files(cfg, "Mix") == ["Alpha - One.mp3", "Gamma - Three.mp3"]


def test_undo_of_piped_remove_restores_the_pin(cfg: MusicConfig) -> None:
    make(cfg, "Mix", "Alpha - One", "Gamma - Three", pin=True)
    before = load_manifest(cfg.state_dir)
    assert cli(cfg, "list Mix | where artist:gamma | remove Mix") == 0
    assert cli(cfg, "undo", "Mix") == 0
    assert load_manifest(cfg.state_dir) == before


def test_undo_of_add_survives_the_next_sync(cfg: MusicConfig) -> None:
    mix = [remote("One", "Alpha", "Mix", 1)]
    run(cfg, FakeSource(mix))
    assert cli(cfg, "add", "Gamma - Three", "-p", "Mix") == 0
    assert cli(cfg, "undo", "Mix") == 0
    run(cfg, FakeSource(mix))
    assert files(cfg, "Mix") == ["Alpha - One.mp3"]


def test_undo_of_a_snapshot_without_pins_leaves_pins_alone(cfg: MusicConfig) -> None:
    """Older versions wrote the pins like this."""
    make(cfg, "Mix", "Alpha - One", "Gamma - Three", pin=True)
    for path in cfg.state_dir.rglob("*.pins.json"):
        path.unlink()
    before = load_manifest(cfg.state_dir)
    assert cli(cfg, "undo", "Mix") == 0
    assert files(cfg, "Mix") == ["Alpha - One.mp3"]
    assert load_manifest(cfg.state_dir) == before


def test_undo_of_a_created_playlist_removes_it_and_nothing_else(sandbox: Path) -> None:
    """The second `undo` takes back the first."""
    cfg = extend(sandbox, "\n[sinks.mpd]\nenabled = true\n")
    make(cfg, "Liked", "Alpha - One", "Beta - Two")
    assert cli(cfg, "merge", "Liked", "-p", "New") == 0
    assert (sandbox / "mpd" / "New.m3u").exists()
    assert cli(cfg, "-n", "undo") == 0
    assert open_app(cfg).store.names() == ["Liked", "New"]
    assert cli(cfg, "undo") == 0
    assert open_app(cfg).store.names() == ["Liked"]
    assert files(cfg, "Liked") == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert not (sandbox / "mpd" / "New.m3u").exists() and not (cfg.playlists_dir / "New").exists()
    assert "New" not in load_manifest(cfg.state_dir)
    assert cli(cfg, "undo") == 0
    assert files(cfg, "New") == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert len(load_manifest(cfg.state_dir)["New"]) == 2


def test_undo_of_a_created_playlist_keeps_the_one_on_the_server(
    sandbox: Path, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_SUBSONIC_PASSWORD", "pw")
    cfg = extend(sandbox, f'\n[sinks.subsonic]\nenabled = true\nurl = "{url}"\nuser = "me"\n')
    server.routes[("GET", "/rest/getPlaylists")] = ok(playlists={"playlist": [{"id": "p", "name": "Pulled"}]})
    open_app(cfg).store.save("Pulled", [PlaylistEntry(1, "Alpha - One", "../Tracks/Alpha - One.mp3")])
    assert cli(cfg, "undo") == 0
    assert open_app(cfg).store.names() == []
    assert server.requests == []


def test_undo_restores_pins_of_files_merged_since(cfg: MusicConfig) -> None:
    make(cfg, "Mix", "Alpha - One", "Gamma - Three", pin=True)
    assert cli(cfg, "remove", "-p", "Mix", "--", "Gamma") == 0
    (cfg.tracks_dir / "Gamma - Three.mp3").unlink()
    record_merged(cfg.state_dir, {"Gamma - Three.mp3": "Beta - Two.mp3"})
    assert cli(cfg, "undo", "Mix") == 0
    assert [p["file"] for p in load_manifest(cfg.state_dir)["Mix"]] == ["Alpha - One.mp3", "Beta - Two.mp3"]


def test_import_does_not_confuse_files_with_the_same_name(
    cfg: MusicConfig, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The first file is recognised, and not copied again."""
    for album in ("a", "b"):
        (tmp_path / album).mkdir()
        (tmp_path / album / "01.mp3").write_bytes(f"audio of {album}".encode())
    (tmp_path / "list.m3u8").write_text(
        "#EXTM3U\n#EXTINF:5,A - First\na/01.mp3\n#EXTINF:6,B - Second\nb/01.mp3\n"
    )
    argv = ["--json", "import", str(tmp_path / "list.m3u8"), "-p", "Imp", "--force", "--no-download"]
    assert cli(cfg, *argv) == 1
    assert [(cfg.tracks_dir / f).read_bytes() for f in files(cfg, "Imp")] == [b"audio of a"]
    assert "B - Second" in capsys.readouterr().out
    assert cli(cfg, *argv) == 1
    assert [(cfg.tracks_dir / f).read_bytes() for f in files(cfg, "Imp")] == [b"audio of a"] * 2


def test_batch_keeps_commas_in_playlist_names(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    track = {"title": "T", "artists": ["A"]}
    path.write_text(json.dumps([{"name": "Rock, Pop", "tracks": [track, {**track, "playlist": "X, Y"}]}]))
    assert [item.playlists for item in load_batch_file(path)] == [("Rock, Pop",), ("X", "Y")]


def test_actions_after_add_see_the_localized_tracks(
    cfg: MusicConfig, spotdl: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The second `add` does not try it again."""
    spotdl([*RECS, {**RECS[0], "artist": "New", "title": "Song"}])
    out = tmp_path / "out.m3u8"
    assert cli(cfg, f"recommend --genre g --include-known | add Mix | add Other | export {out}") == 1
    assert files(cfg, "Mix") == files(cfg, "Other") == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert out.read_text().count(".mp3") == 2
    assert capsys.readouterr().err.count("Failed to download") == 1


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_piped_tracks_keep_their_duration(
    cfg: MusicConfig, flags: list[str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The song is in no playlist, so it is read from the file."""
    store = open_app(cfg).store
    store.save("Liked", [PlaylistEntry(215, "Alpha - One", "../Tracks/Alpha - One.mp3")])
    with wave.open(str(cfg.tracks_dir / "New - Song.wav"), "wb") as audio:
        audio.setparams((1, 1, 8000, 0, "NONE", ""))
        audio.writeframes(b"\0" * 8000 * 3)
    assert cli(cfg, *flags, "list", "Liked") == 0
    monkeypatch.setattr("sys.stdin", io.StringIO(capsys.readouterr().out))
    assert cli(cfg, "add", "-p", "Mix") == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("New - Song"))
    assert cli(cfg, "add", "-p", "Mix") == 0
    assert [e.duration for e in store.load("Mix")] == [215, 3]


def test_labels_starting_with_a_bracket_are_tracks(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    (cfg.tracks_dir / "[ALEXANDROS] - Wataridori.mp3").write_bytes(b"x")
    store = open_app(cfg).store
    found = parse_tracks(store, "[ALEXANDROS] - Wataridori\nAlpha - One\n")
    assert [t.filename for t in found] == ["[ALEXANDROS] - Wataridori.mp3", "Alpha - One.mp3"]
    assert [t.label for t in parse_tracks(store, '[\n  {"label": "Alpha - One"}\n]')] == ["Alpha - One"]
    with pytest.raises(UsageError):
        parse_tracks(store, '{"data": [{"label": "Alpha')

    assert cfg.path is not None
    cfg.path.write_text(cfg.path.read_text() + '\n[history]\nsource = "brackets"\n')
    plays = [Play(datetime.now(UTC), "[ALEXANDROS]", "Wataridori")]
    monkeypatch.setitem(HISTORY._items, "brackets", FakeHistory(plays))
    tracks = execute("history", Run(open_app(load_config(cfg.path)), refresh=False))
    assert [t.filename for t in tracks] == ["[ALEXANDROS] - Wataridori.mp3"]


def test_apostrophes_in_pipeline_words(cfg: MusicConfig) -> None:
    def words(text: str) -> list[list[str]]:
        return [[w.text for w in c.args] for c in parse(Source(text), {})[0].calls]

    assert words("search don't 'stop it' | add \"It's\" rock'n'roll") == [
        ["don't", "stop it"],
        ["It's", "rock'n'roll"],
    ]
    [nested] = parse(Source("add Don't (search I'm)"), {})[0].calls
    assert [w.text for w in nested.args] == ["Don't"] and nested.input is not None
    assert [w.text for w in nested.input.calls[0].args] == ["I'm"]
    assert cli(cfg, "search don't worry") == 0


@pytest.mark.parametrize("where", ['artist:"Chase', "artist:'Chase Atlantic", '"', 'a "b'])
def test_unclosed_quote_in_a_filter_is_an_error(cfg: MusicConfig, where: str) -> None:
    assert cli(cfg, "list", "--where", where) == 2


def test_move_inserts_a_repeated_track_once(cfg: MusicConfig) -> None:
    make(cfg, "A", "Alpha - One")
    make(cfg, "B", "Alpha - One", "Beta - Two")
    assert cli(cfg, "merge", "A", "B", "-p", "C", "--move") == 0
    assert files(cfg, "C") == ["Alpha - One.mp3", "Beta - Two.mp3"]


def test_concurrent_index_updates_do_not_crash(cfg: MusicConfig) -> None:
    for i in range(300):
        (cfg.tracks_dir / f"A{i} - T.mp3").write_bytes(b"x")
    tags = {p.name: Tags() for p in cfg.tracks_dir.iterdir()}
    SearchIndex(cfg.state_dir).update(cfg.tracks_dir, {"Alpha - One.mp3": Tags()})
    (cfg.tracks_dir / "Alpha - One.mp3").write_bytes(b"changed")
    gate = threading.Barrier(3)

    def update() -> None:
        index = SearchIndex(cfg.state_dir)
        gate.wait()
        index.update(cfg.tracks_dir, tags)

    with ThreadPoolExecutor(3) as pool:
        for future in [pool.submit(update) for _ in range(3)]:
            future.result()
    hits = SearchIndex(cfg.state_dir).find("t").tagged
    assert len(hits) == len(set(hits)) and set(hits) >= {n for n in tags if n.endswith(" - T.mp3")}


@pytest.mark.parametrize("damage", ["header", "inside"])
def test_damaged_search_index_is_rebuilt(cfg: MusicConfig, damage: str) -> None:
    path = cfg.state_dir / "search.db"
    assert cli(cfg, "search", "alpha") == 0
    content = path.read_bytes()
    path.write_bytes(b"not a database" * 100 if damage == "header" else content[:4096] + b"\xff" * 20000)
    path.with_name("search.db-journal").write_bytes(b"left over")
    found = execute("search alpha", Run(open_app(cfg), refresh=False))
    assert [t.filename for t in found] == ["Alpha - One.mp3"]


def test_locked_search_index_is_not_deleted(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    index = SearchIndex(cfg.state_dir)
    before = index.path.stat().st_ino
    monkeypatch.setattr(SearchIndex, "_connect", lambda self: sqlite3.connect(self.path, timeout=0))
    with closing(sqlite3.connect(index.path)) as other:
        other.execute("BEGIN EXCLUSIVE")
        with pytest.raises(sqlite3.OperationalError):
            SearchIndex(cfg.state_dir)
    assert index.path.stat().st_ino == before


def test_starting_lastfm_auth_keeps_the_working_session(
    cfg: MusicConfig, fake: tuple[FakeServer, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server, url = fake
    monkeypatch.setenv("MUSICCTL_LASTFM_API_KEY", "k")
    monkeypatch.setenv("MUSICCTL_LASTFM_API_SECRET", "s")
    monkeypatch.setattr(lastfm_mod, "API", url + "/2.0/")
    server.routes[("GET", "/2.0/")] = {"token": "t", "session": {"key": "sk2", "name": "me"}}
    path = lastfm_mod.session_path(cfg)
    atomic_write_text(path, json.dumps({"key": "sk1", "name": "me"}))
    assert cli(cfg, "auth", "lastfm") == 0
    assert json.loads(path.read_text()) == {"key": "sk1", "name": "me", "pending_token": "t"}
    path.write_text("{damaged")
    assert cli(cfg, "auth", "lastfm") == 0
    assert cli(cfg, "auth", "lastfm", "--finish") == 0
    assert json.loads(path.read_text()) == {"key": "sk2", "name": "me"}


@pytest.mark.parametrize("answer", [b"", b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{"])
def test_dropped_connection_is_retried_then_reported(answer: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0.0)
    requests: list[bytes] = []
    with socket.create_server(("127.0.0.1", 0)) as server:

        def drop() -> None:
            for _ in range(http.MAX_ATTEMPTS):
                conn, _address = server.accept()
                with conn:
                    requests.append(conn.recv(4096))
                    conn.sendall(answer)

        thread = threading.Thread(target=drop, daemon=True)
        thread.start()
        with pytest.raises(MusicctlError):
            http.request_json("GET", f"http://127.0.0.1:{server.getsockname()[1]}/x")
        thread.join(5)
    assert len(requests) == http.MAX_ATTEMPTS


def test_json_sync_prints_only_json(cfg: MusicConfig, spotdl: Any, capfd: pytest.CaptureFixture[str]) -> None:
    song = {
        "name": "New", "artists": ["Zeta"], "artist": "Zeta", "song_id": "id1", "duration": 5,
        "url": "https://open.spotify.com/track/1", "list_name": "Mix", "list_url": "u", "list_position": 1,
    }  # fmt: skip
    spotdl(saved=[song])
    assert cfg.path is not None
    cfg.path.write_text(cfg.path.read_text() + '\n[spotify]\nqueries = ["saved"]\n')
    assert cli(cfg, "--json", "sync") == 1
    out, err = capfd.readouterr()
    assert json.loads(out)["command"] == "sync"
    assert "Processing query" in err


@pytest.mark.parametrize("tail", ["", "/", "?si=1", "/playlists"])
def test_profile_urls_keep_the_whole_user_name(tail: str) -> None:
    match = spotify_fetch.USER_URL.match(f"https://open.spotify.com/user/john_doe.x-1{tail}")
    assert match is not None and match.group(1) == "john_doe.x-1"
