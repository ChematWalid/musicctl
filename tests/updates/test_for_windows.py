"""How the installer of Windows is started. What it does is tried on GitHub."""

from __future__ import annotations

import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
from collections.abc import Sequence
from pathlib import Path, PureWindowsPath
from typing import cast

import pytest

from musicctl.cli import main
from musicctl.commands import update
from musicctl.core.config import MusicConfig
from musicctl.platform.windows import release
from musicctl.updates import installing, memory, source, with_setup

NAME = "Zoë O'Neil’s $HOME %TEMP% `n {0} & 音乐"
"""What a user of Windows, and so a folder, can be called."""


def by_the_rules_of_windows(line: str) -> list[str]:
    """The arguments that a program gets: `CommandLineToArgvW`, without its rule for two quotation marks."""
    words, word, quoted, backslashes, begun = [], "", False, 0, False
    for letter in line + " ":
        if letter == "\\":
            backslashes, begun = backslashes + 1, True
            continue
        if letter == '"':
            word += "\\" * (backslashes // 2)
            if backslashes % 2:
                word += '"'
            else:
                quoted = not quoted
            backslashes, begun = 0, True
            continue
        word, backslashes = word + "\\" * backslashes, 0
        if letter == " " and not quoted:
            words += [word] if begun else []
            word, begun = "", False
        else:
            word, begun = word + letter, True
    return words


def script(monkeypatch: pytest.MonkeyPatch, open_gui: Sequence[str]) -> str:
    """What PowerShell is told, after the way through the command line."""
    monkeypatch.setenv("SYSTEMROOT", "C:/Windows")
    folder = PureWindowsPath("C:/Users", NAME, "update")
    command = release.setup_command(
        cast(Path, folder / "9/setup.exe"), cast(Path, folder / "ended"), open_gui
    )
    received = by_the_rules_of_windows(subprocess.list2cmdline(command))
    assert received == command and '"' not in command[-1] and "\n" not in command[-1]
    assert PureWindowsPath(received[0]).name == "powershell.exe"
    assert received[1:-1] == ["-NoProfile", "-NonInteractive", "-Command"]
    return received[-1]


def words_of_powershell(text: str) -> list[str]:
    """The texts between single quotes, where PowerShell also takes curly ones and two stand for one."""
    found = re.findall("['‘’‚‛]((?:[^'‘’‚‛]|(['‘’‚‛])\\2)*)['‘’‚‛]", text)
    return [re.sub("(['‘’‚‛])\\1", r"\1", word) for word, _ in found]


def test_every_name_of_a_user_arrives_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    home = f"C:\\Users\\{NAME}"
    ended, options, log, setup, gui, option, config = words_of_powershell(
        script(monkeypatch, open_gui=(f"{home}\\gui.exe", "--config", f"{home}\\c.toml"))
    )
    assert (ended, setup) == (f"{home}\\update\\ended", f"{home}\\update\\9\\setup.exe")
    assert log == f"{home}\\update\\9\\setup.log"
    assert (gui, option, config) == (f"{home}\\gui.exe", "--config", f"{home}\\c.toml")
    assert options == "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="


def test_the_gui_is_opened_if_the_installer_did_not(monkeypatch: pytest.MonkeyPatch) -> None:
    text = script(monkeypatch, open_gui=("gui.exe",))
    assert text.index("catch") < text.index("ExitCode") < text.index("Get-Process musicctl-gui")
    assert "-ArgumentList" not in text.partition("Get-Process")[2]
    assert "musicctl-gui" not in script(monkeypatch, open_gui=())


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell of Windows")
@pytest.mark.parametrize("starts", [True, False])
def test_powershell_notes_the_code_or_why_nothing_started(tmp_path: Path, starts: bool) -> None:
    folder = tmp_path / NAME
    folder.mkdir()
    setup, ended = folder / "setup.exe", folder / "ended"
    if starts:
        shutil.copy(Path(os.environ["SYSTEMROOT"], "System32/whoami.exe"), setup)
    subprocess.run(release.setup_command(setup, ended, open_gui=()), check=True, timeout=60)
    said = ended.read_text(encoding="utf-8-sig").strip()
    assert said and said.isdecimal() is starts


def test_when_windows_starts_nothing_the_user_is_told_so_and_the_gui_opens(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refused(command: list[str], folder: Path) -> int:
        raise PermissionError("blocked by your administrator")

    monkeypatch.setattr(with_setup, "SETUP", "setup-{}.exe")
    monkeypatch.setattr(with_setup, "setup_command", lambda setup, ended, open_gui: [str(setup)])
    monkeypatch.setattr(with_setup, "start_apart", refused)
    opened: list[bool] = []
    monkeypatch.setattr(installing, "open_the_gui", lambda command: opened.append(True))
    monkeypatch.setattr(update, "_known_or_looked", lambda ctx: memory.Known())
    monkeypatch.setattr(
        installing, "install", lambda *_: with_setup.put(tmp_path / "99.0.0", "99.0.0", open_gui=("gui",))
    )
    assert main(["-c", str(cfg.path), "-q", "update", "install", "--open-gui"]) == 1
    failed = memory.load(cfg.state_dir).failed
    assert "did not start" in failed and "blocked by" in failed and failed.endswith("/releases/tag/v99.0.0")
    assert opened == [True]


def test_the_gui_is_not_opened_while_the_installer_goes_on(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[bool] = []
    monkeypatch.setattr(installing, "open_the_gui", lambda command: opened.append(True))
    monkeypatch.setattr(update, "_known_or_looked", lambda ctx: memory.Known())
    monkeypatch.setattr(installing, "install", lambda *_: False)
    assert main(["-c", str(cfg.path), "-q", "update", "install", "--open-gui"]) == 0 and opened == []


@pytest.mark.parametrize("known", [False, True])
def test_a_new_windows_gets_the_certificate_and_is_asked_again(
    monkeypatch: pytest.MonkeyPatch, known: bool
) -> None:
    asked: list[list[str]] = []

    def answer(address: str) -> str:
        if not (known or asked):
            raise urllib.error.URLError(ssl.SSLCertVerificationError("unknown"))
        return address

    monkeypatch.setattr(source, "_open", answer)
    monkeypatch.setattr(source, "find_program", lambda name: f"/bin/{name}")
    monkeypatch.setattr(source.jobs, "run", lambda command, **options: asked.append(command))
    assert source._open_with_new_certificates("https://github.com/a") == "https://github.com/a"
    assert asked == ([] if known else [["/bin/curl", "--silent", "--head", "https://github.com/a"]])


@pytest.mark.parametrize(
    ("noted", "told"),
    [
        (
            b"\xef\xbb\xbf5\r\n",
            "The installer of musicctl 99.0.0 did not finish. Try again, or get it yourself: "
            "https://github.com/ChematWalid/musicctl/releases/tag/v99.0.0\nIt ended with 5. What it did is in ",
        ),
        (
            "\ufeffVirus gefunden: Zoë.\r\n".encode(),
            "Windows did not start the installer of musicctl 99.0.0: Virus",
        ),
        (b"", "was stopped before it was done"),
    ],
)
def test_what_powershell_noted_is_told_with_the_way_by_hand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, noted: bytes, told: str
) -> None:
    monkeypatch.setattr(memory, "SETUP", "setup-{}.exe")
    folder = memory.folder(tmp_path)
    folder.mkdir()
    (folder / memory.ENDED).write_bytes(noted)
    known = memory.Known(attempt=memory.Attempt("99.0.0", "windows 999999999 1"))
    failed = memory.failure(tmp_path, known, "0.4.0")
    assert told in failed and "it yourself: https://github.com/" in failed
    assert "/releases/tag/v99.0.0" in failed.splitlines()[0]
