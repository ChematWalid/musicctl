"""doctor, undo, play, config and completion."""

from __future__ import annotations

import errno
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core import config as config_module
from musicctl.core.manifest import pin_track
from musicctl.core.snapshots import Snapshots
from musicctl.platform import writing
from tests.conftest import GIT_BASH, MODES, on_linux


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


def add(sandbox: Path, playlist: str, *stems: str) -> None:
    for stem in stems:
        assert (
            run(
                sandbox,
                "add",
                str(sandbox / "Tracks" / f"{stem}.mp3"),
                "-p",
                playlist,
                "--no-refresh",
                "--no-pin",
            )
            == 0
        )


def files(sandbox: Path, name: str) -> list[str]:
    lines = (sandbox / "Playlists" / f"{name}.m3u8").read_text().splitlines()
    return [Path(line).name for line in lines if line and not line.startswith("#")]


def test_undo_restores_previous_contents_and_redoes(sandbox: Path) -> None:
    """The links are restored too. An undo can be undone."""
    add(sandbox, "Mix", "Alpha - One", "Beta - Two")
    assert run(sandbox, "rm", "Mix", "1", "--no-refresh") == 0
    assert files(sandbox, "Mix") == ["Beta - Two.mp3"]
    assert run(sandbox, "undo", "--no-refresh") == 0
    assert files(sandbox, "Mix") == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert (sandbox / "Playlists" / "Mix" / "Alpha - One.mp3").exists()
    assert run(sandbox, "undo", "mix", "--no-refresh") == 0
    assert files(sandbox, "Mix") == ["Beta - Two.mp3"]


def test_undo_with_nothing_to_undo(sandbox: Path) -> None:
    assert run(sandbox, "undo") == 2


def test_doctor_reports_and_fixes(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """
    There is an entry without its file, an entry without its link, and a file that is probably a duplicate and
    in no playlist. The link of the first one is the last copy of the song, so it stays.
    """
    add(sandbox, "Mix", "Alpha - One", "Beta - Two", "Gamma - Three")
    (sandbox / "Tracks" / "Gamma - Three.mp3").unlink()
    (sandbox / "Playlists" / "Mix" / "Beta - Two.mp3").unlink()
    (sandbox / "Tracks" / "Beta - Two (1).mp3").write_bytes(b"dup")
    pin_track(sandbox / "state", "Mix", "Gone.mp3", "Gone", 1)
    capsys.readouterr()
    assert (
        run(
            sandbox,
            "doctor",
            "--json",
            "--only",
            "playlist-entries",
            "playlist-links",
            "pins",
            "duplicates",
            "orphans",
        )
        == 1
    )
    found = {f["check"] for f in json.loads(capsys.readouterr().out)["data"]["findings"]}
    assert found == {"playlist-entries", "playlist-links", "pins", "duplicates", "orphans"}
    assert (
        run(sandbox, "doctor", "--fix", "--json", "--only", "playlist-entries", "playlist-links", "pins") == 0
    )
    fixed = json.loads(capsys.readouterr().out)["data"]["fixed"]
    assert fixed == {"playlist-entries": 1, "playlist-links": 1, "pins": 1}
    assert files(sandbox, "Mix") == ["Alpha - One.mp3", "Beta - Two.mp3"]
    assert sorted(p.name for p in (sandbox / "Playlists" / "Mix").iterdir()) == [
        "Alpha - One.mp3",
        "Beta - Two.mp3",
        "Gamma - Three.mp3",
    ]
    assert run(sandbox, "doctor", "--only", "playlist-entries", "playlist-links", "pins") == 0


@on_linux(MODES)
def test_doctor_fixes_secret_permissions(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from musicctl.health import secrets_perms

    secrets = sandbox / "secrets.toml"
    secrets.write_text('token = "x"\n')
    secrets.chmod(0o644)
    monkeypatch.setattr(secrets_perms, "SECRETS_PATH", secrets)
    assert run(sandbox, "doctor", "--only", "secrets") == 1
    assert run(sandbox, "doctor", "--only", "secrets", "--fix") == 0
    assert oct(secrets.stat().st_mode & 0o777) == "0o600"


def test_play_builds_player_command(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    add(sandbox, "Mix", "Alpha - One")
    capsys.readouterr()
    assert run(sandbox, "-n", "play", "mix", "--player", "mpv", "--start", "1", "--json") == 0
    cmd = json.loads(capsys.readouterr().out)["data"]["command"]
    assert cmd == ["mpv", "--no-video", f"--playlist={sandbox / 'Playlists' / 'Mix.m3u8'}"]
    assert run(sandbox, "play", "nope", "--player", "mpv") == 2


def test_config_init_and_migrate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The file of the old place is still read. `init` never overwrites."""
    new, legacy = tmp_path / "new" / "config.toml", tmp_path / "old" / "config.toml"
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", new)
    monkeypatch.setattr(config_module, "LEGACY_CONFIG_PATH", legacy)
    from musicctl.commands import config_cmd

    monkeypatch.setattr(config_cmd, "DEFAULT_CONFIG_PATH", new)
    monkeypatch.setattr(config_cmd, "LEGACY_CONFIG_PATH", legacy)
    legacy.parent.mkdir()
    legacy.write_text('[paths]\ntracks_dir = "/x"\n')
    assert main(["config", "path", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["path"] == str(legacy)
    assert main(["config", "migrate"]) == 0
    capsys.readouterr()
    assert new.read_text() == legacy.read_text()
    assert main(["config", "path", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["path"] == str(new)
    assert main(["config", "init"]) == 2


def test_config_init_writes_example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "c.toml"
    assert main(["-c", str(target), "config", "init"]) == 0
    assert "[sinks.device]" in target.read_text()


@pytest.mark.parametrize("action", [["list"], ["list Liked | stats"], ["sync"], ["config", "show"]])
def test_explicit_config_file_must_exist(
    sandbox: Path, action: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The default one must not be used instead."""
    default = sandbox / "config.toml"
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", default)
    for missing in (sandbox / "typo.toml", Path("")):
        assert main(["-c", str(missing), *action]) == 2
        assert f"no config file at {missing.resolve()}" in capsys.readouterr().err
    assert not (sandbox / "typo.toml").exists()


def test_config_path_accepts_a_new_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-c", str(tmp_path / "new.toml"), "config", "path", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["exists"] is False


def test_missing_default_config_means_defaults(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["config", "show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"] == {}
    assert main(["list"]) == 0


def test_completion_scripts_mention_commands(capsys: pytest.CaptureFixture[str]) -> None:
    for shell in ("zsh", "bash"):
        assert main(["completion", shell]) == 0
        script = capsys.readouterr().out
        assert "musicctl" in script and "smart" in script and "doctor" in script


def test_completion_completes_live_values(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Fixed choices are kept."""
    add(sandbox, "Road Trip", "Alpha - One")
    capsys.readouterr()
    assert main(["completion", "zsh"]) == 0
    script = capsys.readouterr().out
    assert ":First playlist:_musicctl_playlists" in script
    assert ":_musicctl_sinks" in script
    assert main(["completion", "values", "sinks"]) == 0
    assert "termusic" in capsys.readouterr().out.split()
    assert "(cliamp all imported lastfm listenbrainz mpris phone)" in script
    assert run(sandbox, "list", "--names") == 0
    assert capsys.readouterr().out.splitlines() == ["Road Trip"]


BASH = GIT_BASH or shutil.which("bash") or "bash"
"""Looked up here, since the tests themselves have an empty PATH."""


def test_completion_completes_the_modes_of_the_player(capsys: pytest.CaptureFixture[str]) -> None:
    """The script is too long for `-c`. It asks the musicctl of these tests, as there is none in the PATH."""
    asks = f'musicctl() {{ "{Path(sys.executable).as_posix()}" -m musicctl "$@"; }}'
    assert main(["completion", "bash"]) == 0
    script = capsys.readouterr().out
    for line, begun, wanted in [
        ("musicctl player shuffle s", "s", "smart"),
        ("musicctl player repeat o", "o", "off one"),
        ("musicctl player mute t", "t", "toggle"),
        ("musicctl player queue m", "m", "move"),
        ("musicctl player seek 1", "1", ""),
    ]:
        call = f"{script}\n{asks}\nCOMP_WORDS=({line}); COMP_CWORD=3; _musicctl_player_values {begun}"
        done = subprocess.run([BASH], input=call.encode(), capture_output=True, check=False)
        assert " ".join(done.stdout.decode().split()) == wanted, done.stderr
    assert main(["completion", "zsh"]) == 0
    assert ":_musicctl_player_values" in capsys.readouterr().out


def test_completion_install_writes_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from musicctl.commands import completion

    target = tmp_path / "comp" / "_musicctl"
    monkeypatch.setitem(completion.INSTALL_PATHS, "zsh", target)
    assert main(["completion", "zsh", "--install"]) == 0
    assert target.read_text().startswith("#compdef musicctl")


@pytest.mark.parametrize("table", ["paths", "download", "sync"])
def test_config_table_of_the_wrong_type_is_named(
    sandbox: Path, table: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (sandbox / "bad.toml").write_text(f'{table} = "x"\n')
    assert main(["-c", str(sandbox / "bad.toml"), "list"]) == 2
    assert f"Config key {table} must be a table" in capsys.readouterr().err


def test_an_empty_folder_setting_is_the_default_and_not_the_working_directory() -> None:
    empty = config_module.config_from_dict(
        {"paths": {"tracks_dir": "", "playlists_dir": "", "state_dir": ""}}
    )
    default = config_module.config_from_dict({})
    assert (empty.tracks_dir, empty.playlists_dir, empty.state_dir) == (
        default.tracks_dir,
        default.playlists_dir,
        default.state_dir,
    )
    assert default.tracks_dir == Path("~/Music/musicctl/Tracks").expanduser().resolve()


def test_a_snapshot_that_could_not_be_written_is_none(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty one would say that there was no playlist, and the next `undo` would delete it."""
    add(sandbox, "Mix", "Beta - Two", "Alpha - One")
    snapshots = Snapshots(sandbox / "state")
    before = snapshots.list("Mix")
    write, replace = Path.write_text, writing.replace

    def write_until_full(path: Path, text: str, **options: Any) -> int:
        if path.suffix != ".m3u8":
            return write(path, text, **options)
        write(path, "", **options)
        raise OSError(errno.ENOSPC, "No space left on device")

    def replace_unless_full(source: Path, target: Path) -> None:
        if snapshots.root in target.parents and target.suffix == ".m3u8":
            raise OSError(errno.ENOSPC, "No space left on device")
        replace(source, target)

    with monkeypatch.context() as full:
        full.setattr(Path, "write_text", write_until_full)
        full.setattr(writing, "replace", replace_unless_full)
        assert run(sandbox, "playlist", "sort", "Mix", "title") == 1
    assert snapshots.list("Mix") == before
    assert files(sandbox, "Mix") == ["Beta - Two.mp3", "Alpha - One.mp3"]
