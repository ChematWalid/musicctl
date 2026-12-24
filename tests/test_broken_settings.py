"""A `config.toml` that cannot be read: what is said, what still works, and the way back to the last good one."""

from __future__ import annotations

import json
import os
import stat
import sys
from codecs import BOM_UTF8
from collections.abc import Callable
from pathlib import Path
from zipfile import ZipFile

import pytest

from musicctl.cli import main
from musicctl.core.config import kept_copy
from musicctl.plugins import _enabled
from musicctl.server.service import Service

type Run = Callable[..., tuple[int, str, str]]

BROKEN = "[sync]\nlink_mode = \n"


@pytest.fixture
def config(sandbox: Path) -> Path:
    return sandbox / "config.toml"


@pytest.fixture
def run(config: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command; returns its exit code and what it printed."""

    def call(*args: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(["-c", str(config), *args])
        return code, *capsys.readouterr()

    return call


@pytest.fixture
def good(config: Path, run: Run) -> bytes:
    """The settings that were read well once, before they broke."""
    assert run("list")[0] == 0
    text = config.read_bytes()
    config.write_text(BROKEN, encoding="utf-8")
    return text


def beside(config: Path) -> list[Path]:
    return [path for path in config.parent.glob("config*") if path != config]


@pytest.mark.parametrize(
    ("text", "where"),
    [
        (BROKEN.encode(), "in line 2 of "),
        (b"[sync]\n\n# caf\xe9\n", "in line 3 of "),
        (b'[sync]\nlink_mode = "', "at the end of "),
        (b"paths = 3\n", "in "),
    ],
)
@pytest.mark.parametrize(
    "command", [["list"], ["config", "options"], ["config", "set", "sync.link_mode", "copy"]]
)
def test_the_message_names_the_file_and_the_line(
    config: Path, run: Run, text: bytes, where: str, command: list[str]
) -> None:
    config.write_bytes(text)
    code, _, err = run(*command)
    assert code == 2
    assert f"musicctl cannot read its settings: there is a mistake {where}{config}. (" in err
    assert config.read_bytes() == text


@pytest.mark.usefixtures("good")
def test_its_path_is_still_told_with_the_folder_of_the_last_good_one(
    sandbox: Path, config: Path, run: Run
) -> None:
    code, out, _ = run("--json", "config", "path")
    assert code == 0
    assert json.loads(out)["data"] == {
        "path": str(config),
        "exists": True,
        "state_dir": str(sandbox / "state"),
    }


def test_the_editor_opens_it_also_when_no_good_one_is_known(
    config: Path, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    config.write_text(BROKEN, encoding="utf-8")
    opened: list[list[str]] = []

    class Done:
        returncode = 0

    def start(line: list[str], **_: object) -> Done:
        opened.append(line)
        return Done()

    monkeypatch.setenv("VISUAL", sys.executable)
    monkeypatch.setattr("musicctl.commands.config_cmd.subprocess.run", start)
    assert run("config", "edit")[0] == 0
    assert opened[0][1:] == [str(config)]


def test_the_way_back_keeps_the_broken_file(config: Path, run: Run, good: bytes) -> None:
    assert json.loads(run("--json", "list")[1])["error"]["action"] == "restore_config"
    code, out, _ = run("config", "restore")
    assert code == 0 and config.read_bytes() == good
    [aside] = beside(config)
    assert aside.read_text(encoding="utf-8") == BROKEN and aside.name in out
    assert run("list")[0] == 0


def test_each_broken_file_is_kept(config: Path, run: Run, good: bytes) -> None:
    for number in range(2):
        config.write_text(f"{BROKEN}# {number}\n", encoding="utf-8")
        assert run("config", "restore")[0] == 0
    assert len(beside(config)) == 2 and config.read_bytes() == good


@pytest.mark.usefixtures("good")
def test_a_dry_run_only_says_it(config: Path, run: Run) -> None:
    assert run("-n", "config", "restore")[0] == 0
    assert config.read_text(encoding="utf-8") == BROKEN and beside(config) == []


@pytest.mark.usefixtures("good")
def test_a_program_gets_the_words_of_the_parser_apart(config: Path, run: Run) -> None:
    error = json.loads(run("--json", "list")[1])["error"]
    assert error["message"] == (
        f"musicctl cannot read its settings: there is a mistake in line 2 of {config}."
    )
    assert error["detail"].startswith("Invalid value")


def test_no_button_leads_nowhere_when_no_good_one_is_known(config: Path, run: Run) -> None:
    config.write_text(BROKEN, encoding="utf-8")
    assert not json.loads(run("--json", "list")[1])["error"].get("action")
    assert run("config", "restore")[0] == 1
    assert config.read_text(encoding="utf-8") == BROKEN and beside(config) == []


def test_settings_that_can_be_read_are_never_replaced(config: Path, run: Run) -> None:
    assert run("list")[0] == 0
    before = config.read_bytes()
    assert run("config", "restore")[0] == 2
    assert config.read_bytes() == before and beside(config) == []


def test_the_copy_follows_the_file_and_only_then_is_written(config: Path, run: Run) -> None:
    assert run("list")[0] == 0
    copy = kept_copy(config)
    os.utime(copy, (1, 1))
    assert run("list")[0] == 0
    assert copy.stat().st_mtime == 1
    config.write_text(config.read_text(encoding="utf-8") + "# mine\n", encoding="utf-8")
    assert run("-n", "list")[0] == 0
    assert copy.stat().st_mtime == 1, "a dry run writes nothing"
    assert run("list")[0] == 0
    assert copy.read_bytes() == config.read_bytes()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such rights")
def test_the_copy_has_the_rights_of_the_file(config: Path, run: Run) -> None:
    for mode in (0o600, 0o640):
        config.chmod(mode)
        assert run("list")[0] == 0
        assert stat.S_IMODE(kept_copy(config).stat().st_mode) == mode


def test_another_file_has_its_own_copy(config: Path, run: Run) -> None:
    assert run("list")[0] == 0
    other = config.with_name("other.toml")
    other.write_text(BROKEN, encoding="utf-8")
    assert main(["-c", str(other), "config", "restore"]) == 1
    assert other.read_text(encoding="utf-8") == BROKEN


def test_a_command_works_when_the_copy_cannot_be_written(config: Path, run: Run) -> None:
    kept_copy(config).parent.parent.mkdir(parents=True, exist_ok=True)
    kept_copy(config).parent.write_text("in the way")
    assert run("list")[0] == 0


def test_a_server_that_starts_with_a_broken_file_can_repair_it(config: Path, good: bytes) -> None:
    service = Service(config)
    assert service.command(["list"])["error"]["action"] == "restore_config"
    assert service.command(["config", "restore"])["ok"]
    assert service.command(["list"])["ok"] and config.read_bytes() == good


def test_a_file_that_an_editor_on_windows_marked_is_read_and_stays_so(
    sandbox: Path, config: Path, run: Run
) -> None:
    """Some put an invisible mark before the first character."""
    config.write_text("\ufeff" + config.read_text(encoding="utf-8").lstrip(), "utf-8", newline="\r\n")
    assert run("config", "set", "sync.playlist_numbering", "true")[0] == 0
    marked = config.read_bytes()
    assert marked.startswith(BOM_UTF8 + b"[paths]\r\n") and marked.count(BOM_UTF8) == 1
    assert b"playlist_numbering = true" in marked
    assert json.loads(run("--json", "config", "show")[1])["data"]["sync"]["playlist_numbering"] is True
    assert kept_copy(config).read_bytes() == marked
    config.write_text(BROKEN, encoding="utf-8")
    assert run("config", "restore")[0] == 0 and config.read_bytes() == marked
    assert _enabled(config)
    archive = sandbox / "backup.zip"
    assert run("backup", "-o", str(archive))[0] == 0
    assert "config.toml" in ZipFile(archive).namelist()
