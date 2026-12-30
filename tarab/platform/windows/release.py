"""What a release has for this system, where the GUI is, and how the installer is started."""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path

GUI_ARCHIVE = ""
"""The GUI comes with the installer."""
SETUP = "tarab-{}-windows-setup.exe"
"""The installer, where `{}` stands for the version."""
RUN_SETUP = (
    "$ended = {ended}; $options = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=' + [char]34 + {log} + [char]34; "
    "try {{ $setup = Start-Process -FilePath {setup} -ArgumentList $options -PassThru -ErrorAction Stop }} "
    "catch {{ Set-Content -LiteralPath $ended -Value $_.Exception.Message -Encoding utf8 }}; "
    "if ($setup) {{ [void]$setup.Handle; $setup.WaitForExit(); "
    "Set-Content -LiteralPath $ended -Value $setup.ExitCode -Encoding ascii }}"
)
"""
Not `-Wait`: that also waits for the GUI that the installer opens. `Handle` keeps the code of a program that ended.
It has no quotation mark, which would need another form in a command line of Windows: `[char]34` is one.
"""
OPEN_GUI = "; if (-not (Get-Process tarab-gui, musicctl-gui -ErrorAction SilentlyContinue)) {{ Start-Process -FilePath {gui}{options} }}"
GUI_OPTION = "([char]34 + {} + [char]34)"
SINGLE_QUOTES = re.compile("['\u2018\u2019\u201a\u201b]")
"""PowerShell takes each of them for the end of a word."""


def gui() -> Path:
    """The GUI is beside the command."""
    return Path(sys.executable).with_name("tarab-gui.exe")


def _quoted(text: object) -> str:
    """`text` as a word of PowerShell in which nothing has a meaning."""
    return "'" + SINGLE_QUOTES.sub(r"\g<0>\g<0>", str(text)) + "'"


def setup_command(setup: Path, ended: Path, open_gui: Sequence[str]) -> list[str]:
    """
    Runs the installer `setup` without questions, and writes the code that it ends with into `ended`,
    or why Windows did not start it.

    The installer ends every program of Tarab and opens the GUI again if it was open; `open_gui` is the command for one
    that had closed before, or when the installer failed. So a program of Windows has to wait for it.
    """
    log = setup.with_suffix(".log")
    script = RUN_SETUP.format(setup=_quoted(setup), log=_quoted(log), ended=_quoted(ended))
    if open_gui:
        program, *options = open_gui
        quoted = ", ".join(GUI_OPTION.format(_quoted(option)) for option in options)
        script += OPEN_GUI.format(gui=_quoted(program), options=quoted and f" -ArgumentList {quoted}")
    shell = Path(os.environ["SYSTEMROOT"], "System32/WindowsPowerShell/v1.0/powershell.exe")
    return [str(shell), "-NoProfile", "-NonInteractive", "-Command", script]
