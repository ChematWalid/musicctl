"""How programs are called."""

from __future__ import annotations

import ntpath
import re
import sys
from contextlib import suppress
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
    "powershell": 'powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/{}/install.ps1 | iex"',
    "musicctl": "musicctl setup --install {}",
}
"""
How each package manager installs something; those of the system come first.

A Windows may be without winget, and the way of Microsoft to get it often fails. Then PowerShell runs the installer of
uv, and musicctl itself gets what is in `DOWNLOADS`.
"""
UNATTENDED: dict[str, tuple[str, ...]] = {
    "winget": (
        *("--exact", "--source", "winget", "--silent", "--disable-interactivity"),
        *("--accept-package-agreements", "--accept-source-agreements"),
    ),
    "uv": (),
    "pipx": (),
    "powershell": ("; trap { Write-Output $_.Exception.Message; exit 1 }",),
    "musicctl": (),
}
"""Those of `INSTALLERS` that ask nothing with these options: musicctl can start them itself."""
DOWNLOADED = "%LOCALAPPDATA%/musicctl/programs"
"""The folder for `DOWNLOADS`, each in one with its name."""
DOWNLOADS = {
    "mpv": (
        "https://github.com/mpv-player/mpv/releases/download/v0.42.0/mpv-v0.42.0-x86_64-w64-mingw32-full.zip",
        "c7d4ff6a67dd33659f71d81efa56335fea2213c7522fd67235f3abf0d9ea1dbd",
    ),
    "ffmpeg": (
        "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
    ),
}
"""Archives of programs that need nothing else, with their SHA-256. The other mpv needs Visual C++."""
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
SEARCH = {"NoDefaultCurrentDirectoryInExePath": "1"}
"""What the environment has to say so that programs are only looked for on the PATH, and not in the current folder first."""
UNREADABLE_BROWSERS = ("chrome", "chromium", "brave", "edge", "opera", "vivaldi")
"""
Browsers whose logins yt-dlp cannot read here: they lock the file while they run, and encrypt it for themselves
(yt-dlp #7271 and #10927).
"""
FOLDERS = (
    "%LOCALAPPDATA%/Microsoft/WinGet/Links",
    "%ProgramFiles%/WinGet/Links",
    "%USERPROFILE%/.local/bin",
    "%ProgramFiles%/MPV Player",
    "%ProgramFiles%/VideoLAN/VLC",
)
"""Where winget, uv and pipx, and the installers of mpv and VLC put programs."""
PATHS = (
    r"HKEY_CURRENT_USER\Environment",
    r"HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
)
"""Where the PATH of a program that starts now comes from. winget adds to it where it cannot make links."""
PLAYERS = ("mpv.file", r"Applications\mpv.exe", r"Applications\vlc.exe")
"""What the installers of players register for opening files, also when the user chose another folder."""
_STARTED = re.compile(r'"([^"]+)"')
"""The program in the command line that opens a file."""
PYTHON = re.compile(r'[A-Za-z]:[\\/][^\x00-\x1f"<>|?*:\ufffd]*?pythonw?\.exe', re.IGNORECASE)


def program_folders() -> list[str]:
    """
    Where programs may be that are not on the PATH of this process.

    The PATH in the registry changes while musicctl runs, and the installers of players do not add to it. Each is
    one that Windows itself starts programs from, or in a folder that only the user or an administrator can change.
    """
    on_path = [folder for key in PATHS for folder in _registered(key, "Path").split(";")]
    commands = [_registered(rf"HKEY_CLASSES_ROOT\{name}\shell\open\command") for name in PLAYERS]
    downloaded = [f"{DOWNLOADED}/{name}" for name in DOWNLOADS]
    players = [str(Path(found[1]).parent) for command in commands if (found := _STARTED.match(command))]
    return [str(Path(ntpath.expandvars(folder))) for folder in (*on_path, *players, *FOLDERS, *downloaded)]


def _registered(key: str, name: str = "") -> str:
    """The text of a value in the registry ("" if there is none)."""
    if sys.platform != "win32":
        return ""
    import winreg

    root, _, path = key.partition("\\")
    with suppress(OSError), winreg.OpenKey(getattr(winreg, root), path) as opened:
        return str(winreg.QueryValueEx(opened, name)[0])
    return ""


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
