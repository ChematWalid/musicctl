"""What a release has for this system, where the GUI is, and how the installer is started."""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

GUI_ARCHIVE = ""
"""The GUI comes with the installer."""
SETUP = "musicctl-{}-windows-setup.exe"
"""The installer, where `{}` stands for the version."""
RUN_SETUP = """
$setup = Start-Process -FilePath {setup} -ArgumentList {options} -PassThru
[void]$setup.Handle
$setup.WaitForExit()
Set-Content -LiteralPath {ended} -Value $setup.ExitCode -Encoding ascii
"""
"""Not `-Wait`: that also waits for the GUI that the installer opens. `Handle` keeps the code of a program that ended."""
OPEN_GUI = """
if (-not (Get-Process musicctl-gui -ErrorAction SilentlyContinue)) {{ Start-Process -FilePath {gui} }}
"""


def gui() -> Path:
    """The GUI is beside the command."""
    return Path(sys.executable).with_name("musicctl-gui.exe")


def _quoted(text: object) -> str:
    """`text` as a word of PowerShell in which nothing has a meaning."""
    return "'" + str(text).replace("'", "''") + "'"


def setup_command(setup: Path, ended: Path, open_gui: bool) -> list[str]:
    """
    Runs the installer `setup` without questions, and writes the code that it ends with into `ended`.

    The installer ends every program of musicctl and opens the GUI again if it was open; `open_gui` also opens one
    that had closed before, or when the installer failed. So a program of Windows has to wait for it.
    """
    log = setup.with_suffix(".log")
    options = f'/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="{log}"'
    script = RUN_SETUP.format(setup=_quoted(setup), options=_quoted(options), ended=_quoted(ended))
    if open_gui:
        script += OPEN_GUI.format(gui=_quoted(gui()))
    shell = Path(os.environ["SYSTEMROOT"], "System32/WindowsPowerShell/v1.0/powershell.exe")
    code = base64.b64encode(script.encode("utf-16-le")).decode()
    return [str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", code]
