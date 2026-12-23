"""How programs are called."""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..reading import read_text

_PLAIN = re.compile(r"(?!-)[\w/\\:=.-]+|-[\w/\\:=-]*")
"""What needs no quotes. PowerShell takes a word with a hyphen before it apart at a dot."""
_ONLY_POWERSHELL = re.compile('["\u201c\u201d\u201e$`]')
"""What means something between double quotes there; it takes typographic quotes for plain ones."""
EDITOR = "notepad"
"""When the user has not chosen one."""
INSTALLERS = {
    "winget": "winget install --id {}",
    "uv": "uv tool install {}",
    "pipx": "pipx install {}",
}
"""How each package manager installs something; those of the system come first."""
UPDATERS = {
    "winget": ("/WinGet/", "winget upgrade --id {}"),
}
"""What is in the path of a program that a package manager of the system has installed, and how it updates that."""
CLIPBOARD = (
    [
        *("powershell", "-NoProfile", "-Command"),
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-Clipboard -Raw",
    ],
)
"""What prints the text in it."""
SPOTDL_PROGRAMS = "~/AppData/Roaming/uv/tools/spotdl/Scripts"
"""Where uv has the programs that came with spotDL."""
NEW_PROGRAMS = ("~/AppData/Local/Microsoft/WinGet/Links", "~/.local/bin")
"""Where winget, and uv and pipx, put programs. They add it to the PATH, but not to that of a running program."""
PYTHON = re.compile(r'[A-Za-z]:[\\/][^\x00-\x1f"<>|?*:\ufffd]*?pythonw?\.exe', re.IGNORECASE)


def complete_path() -> None:
    """Let programs be found that were installed after this one, or a program that started it, began."""
    known = os.environ.get("PATH", "").split(os.pathsep)
    new = [folder for raw in NEW_PROGRAMS if (folder := str(Path(raw).expanduser())) not in known]
    os.environ["PATH"] = os.pathsep.join([*known, *new])


def interpreter(program: Path) -> str | None:
    """
    The Python that a program written in it runs with (None: it does not say). Raises like `read_text`.

    pip, pipx and uv make a small `.exe` which has the path of its Python somewhere inside.
    """
    found = (match[0] for match in PYTHON.finditer(read_text(program, "replace")))
    return next((path for path in found if Path(path).is_file()), None)


def command_line(words: list[str]) -> str:
    """
    `words` as one line for `cmd` and PowerShell.

    A word with a double quote, `$` or a backtick has no form that both read alike: it is written for the
    PowerShell that is part of Windows (5.1). In `cmd`, `%NAME%` is always replaced if there is such a variable.
    """
    return " ".join(map(_quoted, words))


def _quoted(word: str) -> str:
    """A program reads `\\"` as a quote, and `\\\\` before one as a backslash."""
    if _PLAIN.fullmatch(word):
        return word
    word = re.sub(r'(\\*)"', r'\1\1\\"', word)
    word = re.sub(r"(\\+)$", r"\1\1", word)
    if _ONLY_POWERSHELL.search(word):
        return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", word) + "'"
    return f'"{word}"'


def escapes(after: str) -> bool:
    """Whether a backslash before `after` stands for that character, and not for itself."""
    return after != "" and after in "\"'|;()"
