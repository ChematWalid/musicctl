"""How the installer of Windows is started. What it does is tried on GitHub."""

from __future__ import annotations

import base64
import ssl
import urllib.error
from pathlib import Path, PureWindowsPath

import pytest

from musicctl.platform.windows import release
from musicctl.updates import memory, source


def script(monkeypatch: pytest.MonkeyPatch, open_gui: bool) -> str:
    monkeypatch.setenv("SYSTEMROOT", "C:/Windows")
    monkeypatch.setattr(release.sys, "executable", "/app/musicctl.exe")
    folder = Path("/Users/O'Neil/update/99.0.0")
    command = release.setup_command(folder / "setup.exe", folder.parent / "ended", open_gui)
    assert PureWindowsPath(command[0]).name == "powershell.exe" and command[-2] == "-EncodedCommand"
    return base64.b64decode(command[-1]).decode("utf-16-le")


def test_it_asks_nothing_and_leaves_a_log_and_its_code(monkeypatch: pytest.MonkeyPatch) -> None:
    text = script(monkeypatch, open_gui=False).replace("\\", "/")
    for part in ("/VERYSILENT /SUPPRESSMSGBOXES /NORESTART", 'setup.log"', "O''Neil/update/ended'"):
        assert part in text
    assert "O'Neil" not in text.replace("O''Neil", "") and "musicctl-gui" not in text


def test_the_gui_is_opened_if_the_installer_did_not(monkeypatch: pytest.MonkeyPatch) -> None:
    text = script(monkeypatch, open_gui=True)
    assert text.index("ExitCode") < text.index("Get-Process musicctl-gui") < text.index("musicctl-gui.exe'")
    assert "{{" not in text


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


def test_the_code_of_powershell_is_read(tmp_path: Path) -> None:
    folder = memory.folder(tmp_path)
    folder.mkdir()
    (folder / memory.ENDED).write_bytes(b"\xef\xbb\xbf5\r\n")
    known = memory.Known(attempt=memory.Attempt("99.0.0", "windows 999999999 1"))
    assert "ended with 5." in memory.failure(tmp_path, known, "0.4.0")
