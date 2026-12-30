"""Whoever had musicctl, the former name of Tarab, keeps what they had: folders, timers, logins, settings."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tarab.cli import main
from tarab.commands.completion import script
from tarab.core.config import MusicConfig, kept_copy, load_config
from tarab.core.own import command_name
from tarab.core.secrets import env_name, get_secret
from tarab.lyrics import files as lyrics
from tarab.ops.config_file import remember
from tarab.phone.login import Login
from tarab.phone.refusal import Refusal
from tarab.platform import former, own_tasks
from tarab.services import phone
from tarab.themes.store import chosen, keeps
from tests.conftest import on_linux
from tests.test_daily import systemctl, units  # noqa: F401

UNIT = "daily-recommend"


def places(home: Path) -> list[str]:
    """Where a new process with this home keeps the settings, what it remembers, and the songs."""
    code = "from tarab.platform import folders as it; print(it.CONFIG, it.STATE, it.TRACKS, sep='\\n')"
    done = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return done.stdout.splitlines()


@pytest.mark.parametrize(
    ("there", "config", "state", "library"),
    [
        ([], "tarab", "tarab", "Tarab"),
        ([".config/musicctl", ".local/state/musicctl"], "musicctl", "musicctl", "musicctl"),
        ([".config/tarab", ".local/state/musicctl"], "tarab", "musicctl", "musicctl"),
        ([".config/tarab", ".config/musicctl"], "tarab", "tarab", "Tarab"),
        (["Music/musicctl"], "tarab", "tarab", "musicctl"),
        ([".config/tarab", ".local/state/tarab", "Music/musicctl"], "tarab", "tarab", "musicctl"),
    ],
)
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has other folders")
def test_a_folder_counts_where_it_is(
    tmp_path: Path, there: list[str], config: str, state: str, library: str
) -> None:
    for folder in there:
        (tmp_path / folder).mkdir(parents=True)
    expected = [f"~/.config/{config}", f"~/.local/state/{state}", f"~/Music/{library}/Tracks"]
    assert places(tmp_path) == expected
    assert not (tmp_path / ".config/tarab").exists() or ".config/tarab" in there, "looking makes nothing"


def test_the_former_variables_count_where_the_present_ones_are_not_set(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSICCTL_LASTFM_API_KEY", "former")
    assert get_secret("lastfm.api_key") == "former" and env_name("lastfm.api_key").startswith("MUSICCTL_")
    monkeypatch.setenv("TARAB_LASTFM_API_KEY", "present")
    assert get_secret("lastfm.api_key") == "present" and env_name("lastfm.api_key").startswith("TARAB_")


def of_musicctl(folder: Path) -> None:
    """The units that Tarab has just written, as musicctl wrote them."""
    for path in list(folder.glob("tarab-*")):
        text = path.read_text(encoding="utf-8").replace("`tarab timer`", "`musicctl timer`")
        path.unlink()
        (folder / path.name.replace("tarab-", "musicctl-")).write_text(text, encoding="utf-8")


def timer(sandbox: Path, *words: str) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "-q", "timer", *words]) == 0


@on_linux("Windows has the Task Scheduler")
def test_a_timer_of_musicctl_goes_on_until_it_is_turned_off(
    sandbox: Path,
    systemctl: Path,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    timer(sandbox, "enable", "daily", "--at", "07:30")
    of_musicctl(Path("~/.config/systemd/user").expanduser())
    capsys.readouterr()
    assert main(["-c", str(sandbox / "config.toml"), "--json", "timer", "status", "daily"]) == 0
    now = json.loads(capsys.readouterr().out)["data"]
    assert (now["enabled"], now["own"], now["at"]) == (True, False, "07:30")
    assert f"show musicctl-{UNIT}.timer" in (systemctl / "asked").read_text()
    timer(sandbox, "enable", "daily", "--at", "08:15")
    assert units().keys() == {f"musicctl-{UNIT}.service", f"musicctl-{UNIT}.timer"}, "there are never two"
    assert "08:15" in units()[f"musicctl-{UNIT}.timer"]
    timer(sandbox, "disable", "daily")
    assert units() == {}
    timer(sandbox, "enable", "daily")
    assert units().keys() == {f"tarab-{UNIT}.service", f"tarab-{UNIT}.timer"}


@on_linux("Windows has the Task Scheduler")
def test_what_musicctl_added_to_a_unit_of_the_user_is_changed_and_removed(
    sandbox: Path,
    systemctl: Path,  # noqa: F811
) -> None:
    folder = Path("~/.config/systemd/user").expanduser()
    folder.mkdir(parents=True)
    mine = {f"musicctl-{UNIT}.{kind}": "# mine\n" for kind in ("service", "timer")}
    for name, text in mine.items():
        (folder / name).write_text(text)
    added = folder / f"musicctl-{UNIT}.timer.d/musicctl.conf"
    added.parent.mkdir()
    added.write_text("[Timer]\nOnCalendar=*-*-* 07:30:00\n")
    timer(sandbox, "enable", "daily", "--at", "08:15")
    assert "08:15" in added.read_text() and not list(folder.glob("**/tarab*"))
    timer(sandbox, "disable", "daily")
    assert units() == mine


def test_a_task_that_musicctl_changed_goes_back_to_what_it_was() -> None:
    xml = (
        f'<Task xmlns="{own_tasks.SPACE}"><Actions><Exec><Command>mine.exe</Command></Exec></Actions></Task>'
    )
    present = own_tasks.changed(xml, "08:15", "conhost.exe", "sync")
    assert own_tasks.before(present) == xml
    assert own_tasks.before(present.replace(own_tasks.KEPT, own_tasks.KEPT_BEFORE)) == xml
    assert former.unit("tarab-watch") == "musicctl-watch"


def test_the_theme_with_the_former_name_is_that_of_tarab(cfg: MusicConfig) -> None:
    assert cfg.path is not None
    text = cfg.path.read_text(encoding="utf-8")
    cfg.path.write_text(
        text + '\n[gui]\ntheme = "musicctl"\nkeep_colours = ["Nord", "musicctl"]\nfont = "C059"\n'
    )
    now = load_config(cfg.path)
    assert chosen(now) == "Tarab" and keeps(now, "Tarab") and keeps(now, "Nord")
    assert now.section("gui")["font"] == "C059"
    remember(now)
    assert kept_copy(cfg.path).read_text(encoding="utf-8") == cfg.path.read_text(encoding="utf-8")


def test_an_app_on_the_phone_still_logs_in_as_musicctl() -> None:
    def asked(user: str, password: str = "secret") -> dict[str, str]:
        return {"u": user, "s": "salt", "t": hashlib.md5(f"{password}salt".encode()).hexdigest()}

    usual = phone.DEFAULTS.user
    login = Login(usual, "secret", phone.BEFORE.get(usual, ""))
    login.check(asked("tarab"))
    login.check(asked("musicctl"))
    for wrong in (asked("musicctl", "wrong"), asked("somebody"), asked("")):
        with pytest.raises(Refusal):
            login.check(wrong)
    with pytest.raises(Refusal):
        Login("walid", "secret", phone.BEFORE.get("walid", "")).check(asked("musicctl"))


def test_lyrics_that_musicctl_wrote_down_by_listening_are_known_as_such(tmp_path: Path) -> None:
    song = tmp_path / "song.mp3"
    song.touch()
    lines = "[by:musicctl speech-to-text, machine-generated]\n[00:01.00]Hello\n"
    lyrics.sidecar(song).write_text(lines, encoding="utf-8")
    assert lyrics.read(song).machine


def test_the_version_is_said_of_the_command_that_was_started(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An update of 0.4.2 takes the new version only when `musicctl --version` says that it is musicctl."""
    for started, name in {
        "/bin/musicctl": "musicctl",
        "/bin/tarab": "tarab",
        "x/__main__.py": "tarab",
    }.items():
        monkeypatch.setattr(sys, "argv", [started, "--version"])
        with pytest.raises(SystemExit):
            main(["--version"])
        assert command_name() == name and capsys.readouterr().out.startswith(f"{name} ")


def test_the_completion_serves_both_commands() -> None:
    """A completion that is installed for musicctl asks for this script, and looks for its own function."""
    assert '_shtab_musicctl() { _shtab_tarab "$@" }' in script("zsh")
    assert "-F _shtab_tarab musicctl\n" in script("bash")
    assert "musicctl" not in script("tcsh")


def test_plugins_find_the_error_by_its_former_name() -> None:
    from musicctl.errors import MusicctlError

    from tarab.errors import TarabError

    assert MusicctlError is TarabError
