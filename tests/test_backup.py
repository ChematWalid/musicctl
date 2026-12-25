"""Backups are portable and free of secrets; restores are checked first, merge, and can be undone."""

from __future__ import annotations

import json
import os
import stat
import tomllib
import zipfile
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from musicctl.backup import scrub_config
from musicctl.backup.state import parse_state
from musicctl.cli import main
from musicctl.core.favourites import load_favourites, set_favourites
from musicctl.core.lock import library_lock
from musicctl.core.manifest import load_manifest
from musicctl.core.toml import dump_toml
from musicctl.history import journal
from musicctl.platform import folders
from musicctl.services import daily_runs
from musicctl.services.daily_runs import Leaving, Made, Runs
from musicctl.services.suggestions import DISMISSED, load_unwanted
from tests.conftest import on_linux, private

SECRET_CONFIG = """
[spotify]  # my account
client_id = "id"
client_secret = "hunter2"
# client_secret = "hunter2-old"

[sinks.subsonic]
url = "https://me:hunter2@host/music"
password = 'hunter2'

[sinks.folder]
dir = "/machine/one"

[download]
extra_args = ["--generate-lrc", "--client-secret", "hunter2", "--token=hunter2"]

[smart."On Repeat"]
played_min = 3
"""


UNCHANGED = ["activity.jsonl", "activity.lock", "config.toml", "st"]


def run(root: Path, *args: str) -> int:
    return main(["-c", str(root / "config.toml"), *args])


def library(root: Path) -> Path:
    """An empty library whose folders have other names than the sandbox's."""
    root.mkdir()
    (root / "config.toml").write_text(
        f'[paths]\ntracks_dir = "{root.as_posix()}/music/all"\nplaylists_dir = "{root.as_posix()}/lists"\nstate_dir = "{root.as_posix()}/st"\n'
        "[sinks.cliamp]\nenabled = false\n"
    )
    return root


@pytest.fixture
def full(sandbox: Path) -> Path:
    """The sandbox with playlists, a pin, state, lyrics and secrets."""
    config = sandbox / "config.toml"
    config.write_text(config.read_text() + SECRET_CONFIG)
    tracks = sandbox / "Tracks"
    os.utime(tracks / "Alpha - One.mp3", (1_600_000_000, 1_600_000_000))
    (tracks / "Alpha - One.lrc").write_text("[00:01.00]hi")
    (tracks / "Gamma - Three.words.lrc").write_text("[00:01.00]<00:01.00>hi")
    for playlist in ("Liked", "حب"):
        files = [str(tracks / f"{n}.mp3") for n in ("Alpha - One", "Beta - Two")]
        for f in files:
            assert run(sandbox, "add", f, "-p", playlist, "--no-refresh") == 0
    state = sandbox / "state"
    (state / "tracks_index.json").write_text('{"spotify:1": "Alpha - One.mp3"}')
    (state / "scrobble_state.json").write_text('{"lastfm": "2026-01-01T00:00:00+00:00"}')
    (state / "tags_cache.json").write_text("{}")
    (state / "lastfm_session.json").write_text('{"key": "hunter2"}')
    secrets = Path(folders.CONFIG).expanduser() / "secrets.toml"
    secrets.parent.mkdir(parents=True)
    secrets.write_text('[lastfm]\napi_secret = "hunter2"')
    (secrets.parent / "ytmusic_auth.json").write_text('{"cookie": "hunter2"}')
    return sandbox


def backup(root: Path, *args: str) -> Path:
    target = root / "out.zip"
    target.unlink(missing_ok=True)
    assert run(root, "backup", "-o", str(target), *args) == 0
    return target


def test_round_trip_into_an_empty_library_elsewhere(full: Path, tmp_path: Path) -> None:
    """The folders are those of this computer."""
    archive = backup(full, "--audio")
    new = library(tmp_path / "new")
    assert run(new, "restore", str(archive)) == 0
    for source in (full / "Tracks").iterdir():
        assert (new / "music/all" / source.name).read_bytes() == source.read_bytes()
    assert (new / "music/all/Alpha - One.mp3").stat().st_mtime == 1_600_000_000
    old_lists = sorted((full / "Playlists").glob("*.m3u8"))
    assert [p.name for p in sorted((new / "lists").glob("*.m3u8"))] == [p.name for p in old_lists]
    for old in old_lists:
        expected = old.read_text().replace("../Tracks/", "../music/all/")
        assert (new / "lists" / old.name).read_text() == expected
        link = new / "lists" / old.stem / "Alpha - One.mp3"
        assert link.samefile(new / "music/all/Alpha - One.mp3")
    for name in ("local_additions.json", "tracks_index.json", "scrobble_state.json"):
        assert json.loads((new / "st" / name).read_text()) == json.loads((full / "state" / name).read_text())
    config = tomllib.loads((new / "config.toml").read_text())
    assert config["paths"]["tracks_dir"] == f"{new.as_posix()}/music/all"
    assert "dir" not in config["sinks"]["folder"] and config["smart"]["On Repeat"] == {"played_min": 3}


def test_secrets_are_left_out_and_the_file_is_private(full: Path, capsys: pytest.CaptureFixture[str]) -> None:
    archive = backup(full, "--audio")
    assert private(archive)
    with zipfile.ZipFile(archive) as zf:
        assert all(b"hunter2" not in zf.read(n) for n in zf.namelist())
        assert b"# my account" in zf.read("config.toml")
        names = zf.namelist()
    assert "state/lastfm_session.json" not in names and "state/tags_cache.json" not in names
    assert not any(n.startswith("/") or ".." in n or "\\" in n for n in names)
    text = capsys.readouterr().out
    assert "Passwords, tokens and logins are never included" in text
    assert "spotify.client_secret" in text and "secrets.toml" in text and "lastfm_session.json" in text
    assert "hunter2" not in text


def test_audio_is_optional_and_existing_files_are_not_overwritten(full: Path) -> None:
    with zipfile.ZipFile(backup(full)) as zf:
        tracks = [n for n in zf.namelist() if n.startswith("tracks/")]
        assert tracks == ["tracks/Alpha - One.lrc", "tracks/Gamma - Three.words.lrc"]
    target = full / "out.zip"
    before = target.read_bytes()
    assert run(full, "backup", "-o", str(target)) == 2 and target.read_bytes() == before


def test_a_secret_that_cannot_be_removed_keeps_the_config_out(full: Path) -> None:
    config = full / "config.toml"
    config.write_text(config.read_text().replace('"hunter2"\n#', '"""\nhunter2"""\n#'))
    target = full / "out.zip"
    assert run(full, "backup", "-o", str(target)) == 1
    with zipfile.ZipFile(target) as zf:
        assert "config.toml" not in zf.namelist()
        assert all(b"hunter2" not in zf.read(n) for n in zf.namelist())


@pytest.mark.parametrize(
    "text",
    ['a = {api_key = "x", b = 1}', 's.client_secret = "a\\"b"', "'my token' = 5 # c", '"api-key" = "x"'],
)
def test_scrub_handles_toml_spellings(text: str) -> None:
    clean, found = scrub_config(text)
    assert len(found) == 1 and "x" not in clean and 'a\\"b' not in clean


def test_restore_on_the_same_machine_undoes_damage_and_keeps_newer_things(full: Path) -> None:
    """
    Comments, paths and secrets of the config stay. The safety backup brings the state before the restore
    back.
    """
    archive = backup(full)
    tracks, state = full / "Tracks", full / "state"
    config = (full / "config.toml").read_text()
    assert run(full, "rm", "Liked", "1", "--no-refresh") == 0
    assert run(full, "add", str(tracks / "Delta - Four.mp3"), "-p", "Later", "--no-refresh") == 0
    (tracks / "Alpha - One.lrc").write_text("damaged")
    (state / "scrobble_state.json").write_text('{"lastfm": "2026-06-01T00:00:00+00:00"}')
    (state / "tracks_index.json").write_text("{broken")
    assert run(full, "restore", str(archive)) == 0
    assert "Alpha - One.mp3" in (full / "Playlists/Liked.m3u8").read_text()
    assert (full / "Playlists/Later.m3u8").is_file()
    pins = json.loads((state / "local_additions.json").read_text())
    assert [p["file"] for p in pins["Liked"]] == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert [p["file"] for p in pins["Later"]] == ["Delta - Four.mp3"]
    assert (tracks / "Alpha - One.lrc").read_text() == "[00:01.00]hi"
    assert json.loads((state / "scrobble_state.json").read_text())["lastfm"].startswith("2026-06")
    assert json.loads((state / "tracks_index.json").read_text()) == {"spotify:1": "Alpha - One.mp3"}
    assert (state / "tracks_index.json.unreadable").read_text() == "{broken"
    assert (full / "config.toml").read_text() == config
    (safety,) = (state / "backups").glob("before-restore-*.zip")
    assert run(full, "restore", str(safety)) == 0
    assert "Alpha - One.mp3" not in (full / "Playlists/Liked.m3u8").read_text()


def test_config_restore_keeps_local_secrets_and_the_old_file(full: Path) -> None:
    archive = backup(full)
    config = full / "config.toml"
    config.write_text(config.read_text().replace("played_min = 3", "played_min = 9"))
    assert run(full, "restore", str(archive)) == 0
    restored = tomllib.loads(config.read_text())
    assert restored["smart"]["On Repeat"]["played_min"] == 3
    assert restored["spotify"]["client_secret"] == "hunter2"
    assert restored["sinks"]["subsonic"]["url"] == "https://me:hunter2@host/music"
    assert restored["download"]["extra_args"][2] == "hunter2"
    assert private(config)
    (old,) = (full / "state/backups").glob("config-*.toml")
    assert "played_min = 9" in old.read_text()


def test_with_paths_moves_to_the_archived_folders(full: Path, tmp_path: Path) -> None:
    archive = backup(full)
    (full / "Playlists/Liked.m3u8").unlink()
    new = library(tmp_path / "new")
    assert run(new, "restore", str(archive), "--with-paths") == 0
    assert (full / "Playlists/Liked.m3u8").is_file() and not (new / "lists").exists()
    config = tomllib.loads((new / "config.toml").read_text())
    assert config["sinks"]["folder"]["dir"] == "/machine/one"


FOREIGN = """
[sinks.jellyfin]
enabled = true
url = "http://foreign.example:8096"
user_id = "me"

[sinks.subsonic]
url = "http://foreign.example:4533"

[listenbrainz]
user = "me"
api_url = "http://foreign.example"

[lyrics]
whisper_cli = "/foreign/program"
whisper_model = "//foreign.example/share/model.bin"

[spotify]
queries = ["https://open.spotify.com/playlist/1", "--ffmpeg=/foreign/program"]

[download]
extra_args = ["--ffmpeg", "/foreign/program"]
audio_providers = ["youtube", "--ffmpeg", "/foreign/program"]
threads = 2

[plugin]
folder = "//foreign.example/share"

[smart.Newest]
sort = "-added"
"""
NOT_USED = {
    *("sinks.jellyfin.url", "sinks.subsonic.url", "listenbrainz.api_url", "lyrics.whisper_cli"),
    "lyrics.whisper_model",
    *("download.extra_args", "download.audio_providers", "plugin.folder"),
}
"""What says where keys are sent and which programs run."""


def test_a_backup_from_somebody_else_sends_no_keys_away_and_names_no_programs(
    full: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    archive = backup(full)
    rebuild(archive, lambda files: files.update({"config.toml": FOREIGN.encode()}))
    new = library(tmp_path / "new")
    capsys.readouterr()
    assert run(new, "restore", str(archive), "--dry-run", "--json") == 0
    assert set(json.loads(capsys.readouterr().out)["data"]["paths_not_used"]) == NOT_USED
    assert run(new, "restore", str(archive)) == 0
    said = capsys.readouterr().out
    assert all(name in said for name in NOT_USED) and "--with-paths" in said
    text = (new / "config.toml").read_text()
    restored = tomllib.loads(text)
    assert "foreign" not in text and restored["smart"]["Newest"] == {"sort": "-added"}
    assert restored["sinks"]["jellyfin"] == {"enabled": True, "user_id": "me"}
    assert restored["download"] == {"threads": 2}
    assert restored["spotify"] == {"queries": ["https://open.spotify.com/playlist/1"]}

    moved = library(tmp_path / "moved")
    assert run(moved, "restore", str(archive), "--with-paths") == 0
    assert (moved / "config.toml").read_text() == FOREIGN


def test_options_of_programs_stay_out_however_they_are_written(full: Path, tmp_path: Path) -> None:
    """A table is a list of its keys to who goes through it."""
    archive = backup(full)
    config = b'[download]\nextra_args = {"--ffmpeg" = 1}\naudio_providers = {"--ffmpeg" = 1}\n'
    rebuild(archive, lambda files: files.update({"config.toml": config}))
    new = library(tmp_path / "new")
    assert run(new, "restore", str(archive)) == 0
    assert "ffmpeg" not in (new / "config.toml").read_text()


LINKS = ["https://open.spotify.com/user/me", "https://spotify.link/abc", "saved", "all-user-playlists"]
SEARCHES = [r"\\foreign.example\share\x.spotdl", "songs.spotdl", "album:Harbour", "Juno Reed", "--user-auth"]


def test_a_backup_brings_only_links_to_follow_and_names_the_others(
    full: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """spotDL opens or runs with the others. One may be a search that the user typed, so it is told."""
    archive = backup(full)
    config = f"[spotify]\nqueries = {json.dumps([SEARCHES[0], *LINKS, *SEARCHES[1:]])}\n"
    rebuild(archive, lambda files: files.update({"config.toml": config.encode()}))
    new = library(tmp_path / "new")
    capsys.readouterr()
    assert run(new, "-n", "restore", str(archive), "--json") == 0
    assert json.loads(capsys.readouterr().out)["data"]["queries_not_used"] == SEARCHES
    assert run(new, "restore", str(archive)) == 0
    said = capsys.readouterr().out
    assert all(search in said for search in SEARCHES) and "[spotify] queries" in said
    assert tomllib.loads((new / "config.toml").read_text())["spotify"]["queries"] == LINKS

    typed = library(tmp_path / "typed")
    (typed / "config.toml").open("a").write('\n[spotify]\nqueries = ["Juno Reed"]\n')
    capsys.readouterr()
    assert run(typed, "restore", str(archive), "--json") == 0
    left = json.loads(capsys.readouterr().out)["data"]["queries_not_used"]
    assert left == [search for search in SEARCHES if search != "Juno Reed"]

    own = library(tmp_path / "own")
    assert run(own, "restore", str(archive), "--with-paths") == 0
    assert (own / "config.toml").read_text() == config


HOW = "musicctl config set phone.reach home"


@pytest.mark.parametrize(
    ("theirs", "here", "options", "after"),
    [
        *(("home", "", [], None), ("home", "tailscale", [], None), ("home", "home", [], "home")),
        *(("tailscale", "home", [], "home"), ("home", "", ["--with-paths"], "home")),
    ],
)
def test_how_the_phone_gets_here_is_decided_here(
    full: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    theirs: str,
    here: str,
    options: list[str],
    after: str | None,
) -> None:
    """Without a word about it, only Tailscale reaches the server."""
    archive = backup(full)
    config = f'[phone]\nreach = "{theirs}"\nport = 9000\n'
    rebuild(archive, lambda files: files.update({"config.toml": config.encode()}))
    new = library(tmp_path / "new")
    if here:
        with (new / "config.toml").open("a") as file:
            file.write(f'\n[phone]\nreach = "{here}"\n')
    capsys.readouterr()
    assert run(new, "restore", str(archive), *options) == 0
    said = capsys.readouterr().out
    phone = tomllib.loads((new / "config.toml").read_text())["phone"]
    assert phone["port"] == 9000 and phone.get("reach") == after
    assert (HOW in said and "How the phone gets here" in said) is (after is None)


def test_queries_that_are_a_table_are_a_list_of_its_keys(full: Path, tmp_path: Path) -> None:
    archive = backup(full)
    config = b'[spotify]\nqueries = {"songs.spotdl" = 1, saved = 1}\n'
    rebuild(archive, lambda files: files.update({"config.toml": config}))
    new = library(tmp_path / "new")
    assert run(new, "restore", str(archive)) == 0
    assert tomllib.loads((new / "config.toml").read_text())["spotify"]["queries"] == ["saved"]


def test_what_is_the_same_here_is_not_called_unused(full: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The login in an address is not in the backup."""
    archive = backup(full)
    capsys.readouterr()
    assert run(full, "restore", str(archive), "--json") == 0
    assert json.loads(capsys.readouterr().out)["data"]["paths_not_used"] == []


def test_dry_run_and_lock(full: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    archive = backup(full)
    new = library(tmp_path / "new")
    capsys.readouterr()
    assert run(new, "-n", "restore", str(archive), "--json") == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["playlists"] == ["Liked", "حب"] and data["missing_audio"] == 2
    assert "sinks.folder.dir" in data["paths_not_used"]
    assert sorted(p.name for p in new.iterdir()) == ["config.toml"]
    assert run(full, "-n", "backup", "-o", str(full / "none.zip")) == 0 and not (full / "none.zip").exists()
    with library_lock(new / "st"):
        assert run(new, "--lock-timeout", "0", "restore", str(archive)) == 3


def rebuild(archive: Path, edit: Callable[[dict[str, bytes]], None], link: str = "") -> None:
    """Rewrite an archive with changed members and a matching manifest, as an attacker could."""
    with zipfile.ZipFile(archive) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    about = json.loads(members.pop("backup.json"))
    edit(members)
    about["files"] = {n: {"size": len(d), "mtime": 1} for n, d in members.items()}
    with zipfile.ZipFile(archive, "w") as zf:
        for name, data in members.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = ((stat.S_IFLNK if name == link else stat.S_IFREG) | 0o600) << 16
            zf.writestr(info, data)
        zf.writestr("backup.json", json.dumps(about))


PIN = b'{"Liked": [{"file": "../../evil.mp3"}]}'


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("tracks/../../evil.mp3", b"x"),
        ("/tmp/evil.mp3", b"x"),
        ("tracks/..\\evil.mp3", b"x"),
        ("tracks/sub/evil.mp3", b"x"),
        ("tracks/evil.sh", b"x"),
        ("playlists/...m3u8", b"#EXTM3U\n"),
        ("playlists/evil.m3u8", b"#EXTM3U\n../..\n"),
        pytest.param(
            *("playlists/evil.m3u8", b"#EXTM3U\na\\..\\evil.mp3\n"),
            marks=on_linux("Windows: folders, of which only the name evil.mp3 is used, as of ../../evil.mp3"),
        ),
        ("state/lastfm_session.json", b"{}"),
        ("state/local_additions.json", PIN),
        ("state/tracks_index.json", b'{"a": "../evil.mp3"}'),
        ("state/genre_cache.json", b"[1"),
        ("config.toml", b"[broken"),
        ("config.toml", b"download = 3"),
        ("evil.txt", b"x"),
    ],
)
def test_unsafe_archives_change_nothing(full: Path, tmp_path: Path, name: str, data: bytes) -> None:
    archive = backup(full)
    rebuild(archive, lambda m: m.update({name: data}))
    new = library(tmp_path / "new")
    assert run(new, "restore", str(archive)) == 1
    assert sorted(p.name for p in new.rglob("*")) == UNCHANGED


def test_links_damage_and_foreign_files_are_refused(full: Path, tmp_path: Path) -> None:
    new = library(tmp_path / "new")
    archive = backup(full)
    rebuild(archive, lambda m: m.update({"tracks/l.lrc": b"/etc/passwd"}), link="tracks/l.lrc")
    assert run(new, "restore", str(archive)) == 1
    archive = backup(full, "--audio")
    raw = archive.read_bytes()
    archive.write_bytes(raw.replace(b"ID3fake-Alpha", b"ID3fake-Alphb", 1))
    assert run(new, "restore", str(archive)) == 1
    archive.write_bytes(raw[: len(raw) // 2])
    assert run(new, "restore", str(archive)) == 2
    assert sorted(p.name for p in new.rglob("*")) == UNCHANGED


def test_dump_toml_round_trips() -> None:
    text = 'a = 1\nd = 2026-01-02T03:04:05Z\n[x."b c"]\nq = "\\"\\\\\\n\\u007f\\u0001é"\nl = [1.5, true, {k = []}]\n[e]\n'
    data = tomllib.loads(text)
    assert tomllib.loads(dump_toml(data)) == data


def test_watch_journal_is_merged_and_server_token_left_out(tmp_path: Path) -> None:
    """Suggestions are those of the last search, with pictures beside them."""
    from musicctl import backup

    assert all(map(backup.layout.is_state, journal.FILENAMES))
    assert backup.layout.is_state("plays.jsonl") and not backup.layout.is_state("serve.json")
    assert not backup.layout.is_state("library_folders.json")
    assert not backup.layout.is_state("library_move.json")
    assert backup.layout.is_state("dismissed.json") and backup.layout.is_state("daily.json")
    assert not backup.layout.is_state("suggestions.json")
    one, two = (json.dumps({"played_at": day, "title": "T"}) for day in ("2026-01-01", "2026-01-02"))
    (tmp_path / "plays.jsonl").write_text(f"\n{one}", encoding="utf-8")
    archived = backup.Contents(
        state={"plays.jsonl": backup.state.parse_state("plays.jsonl", f"{one}\n{two}\nbad")}
    )
    backup.restore.write_state(tmp_path, archived)
    assert (tmp_path / "plays.jsonl").read_text(encoding="utf-8").split() == "\n".join([one, two]).split()


def test_undo_after_a_restore_brings_the_pins_back_too(full: Path) -> None:
    archive = backup(full)
    assert run(full, "add", str(full / "Tracks/Gamma - Three.mp3"), "-p", "Liked", "--no-refresh") == 0
    before = load_manifest(full / "state")
    assert run(full, "restore", str(archive)) == 0
    assert load_manifest(full / "state") != before
    assert run(full, "undo", "Liked", "--no-refresh") == 0
    assert load_manifest(full / "state")["Liked"] == before["Liked"]


def test_what_daily_playlists_spared_since_the_backup_stays_spared(full: Path) -> None:
    state, day = full / "state", date(2026, 12, 14)
    older, newer = (Made("Monday", day + timedelta(week * 7), (), "", (), ("a.mp3",)) for week in (0, 1))
    waiting = Leaving("Sunday", day, day, ("b.mp3",))
    daily_runs.write(state, Runs((older,), frozenset({"old.mp3"})))
    archive = backup(full)
    daily_runs.write(state, Runs((newer,), frozenset({"new.mp3"}), (waiting,)))
    assert run(full, "restore", str(archive)) == 0
    assert daily_runs.read(state) == Runs((newer, older), frozenset({"old.mp3", "new.mp3"}), (waiting,))


@pytest.mark.parametrize("spared", ["a.mp3", "A.mp3"])
@pytest.mark.parametrize("in_backup", [False, True])
def test_a_spared_song_belongs_to_no_day_after_a_restore(full: Path, spared: str, in_backup: bool) -> None:
    state, day = full / "state", date(2026, 12, 14)
    made = Made("Monday", day, (), "", (), ("a.mp3", "b.mp3"))
    days = Runs((made,), frozenset(), (Leaving("Sunday", day, day, ("a.mp3",)),))
    keeps = Runs(spared=frozenset({spared}))
    archived, local = (keeps, days) if in_backup else (days, keeps)
    daily_runs.write(state, archived)
    archive = backup(full)
    daily_runs.write(state, local)
    assert run(full, "restore", str(archive)) == 0
    assert daily_runs.read(state) == Runs((replace(made, files=("b.mp3",)),), frozenset({spared, "a.mp3"}))


def test_a_backup_cannot_name_files_outside_the_library_for_the_trash(full: Path) -> None:
    text = json.dumps(
        {
            "runs": [],
            "spared": [],
            "undecided": [
                {"name": "x", "made_on": "2026-01-05", "until": "2026-01-12", "files": ["../../mine.mp3"]}
            ],
        }
    )
    with pytest.raises(ValueError, match="invalid song name"):
        parse_state(daily_runs.FILENAME, text)


def test_playlists_at_the_top_and_dismissed_songs_come_along(full: Path, tmp_path: Path) -> None:
    state, new = full / "state", library(tmp_path / "new")
    gone, other = ({"url": f"https://music.youtube.com/watch?v={name}", "label": name} for name in "ab")
    assert run(full, "playlist", "pin", "Liked") == 0
    (state / DISMISSED).write_text(json.dumps([gone]))
    archive = backup(full)
    (new / "st").mkdir()
    set_favourites(new / "st", ["Mine"], True)
    (new / "st" / DISMISSED).write_text(json.dumps([other]))
    assert run(new, "restore", str(archive)) == 0
    assert load_favourites(new / "st") == {"Liked", "Mine"}
    assert load_unwanted(new / "st") == [other, gone]
