"""What the first start asks: folders, programs, logins and choices, each on its own and at any time again."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig, expand_path, resolve_config_path
from ..core.toml import set_key
from ..download.spotdl_env import find_spotdl, run_json_helper
from ..download.tools import find_bin, find_ffmpeg, find_ytdlp
from ..errors import MusicctlError, UsageError
from ..helpers import HELPERS_DIR
from ..ops.config_file import rewrite
from ..ops.library import folders
from ..ops.library.adding import songs_in
from ..platform import folders as places
from ..platform.drives import free_space
from ..platform.programs import INSTALLERS, UNATTENDED, find_program
from ..smart.context import EvalContext
from . import daily, suggestions, timers
from .accounts import account_status
from .taste import offered
from .updating import update_command

FOLDER = "musicctl"
"""The suggested library, in the music folder of the user."""
SERVICES = ("spotify", "ytmusic")


@dataclass(frozen=True)
class Program:
    """Another program that musicctl uses.

    Attributes:
        purpose: What for, after "for".
        page: Where it tells how to install it, for a computer without any of the package managers.
        packages: Its name for each of `platform.programs.INSTALLERS` that has it.
        find: Its path; raises `MusicctlError` without it.
        ages: An old one stops working, as the services change.
        title: How its makers write it, if that is not its name.
    """

    purpose: str
    page: str
    packages: dict[str, str]
    find: Callable[[], str]
    ages: bool = False
    title: str = ""


_SYSTEMS = ("pacman", "apt", "dnf", "zypper", "brew")
TOOLS = {
    "winget": {"powershell": "Microsoft.WinGet.Client"},
    "uv": {"winget": "astral-sh.uv"} | dict.fromkeys(("pacman", "dnf", "brew"), "uv"),
    "pipx": {"apt": "pipx"},
}
"""Those of `INSTALLERS` that may have to be installed first, with their own packages."""
TOOL_PAGES = {
    "winget": "https://learn.microsoft.com/windows/package-manager/winget/",
    "uv": "https://docs.astral.sh/uv/getting-started/installation/",
    "pipx": "https://pipx.pypa.io/stable/installation/",
}
"""Where each of `TOOLS` tells how to install it."""

PROGRAMS = {
    "mpv": Program(
        "playing",
        "https://mpv.io/installation/",
        {"winget": "shinchiro.mpv"} | dict.fromkeys(_SYSTEMS, "mpv"),
        partial(find_bin, "mpv"),
    ),
    "yt-dlp": Program(
        "new songs from YouTube",
        "https://github.com/yt-dlp/yt-dlp/wiki/Installation",
        {"winget": "yt-dlp.yt-dlp"} | dict.fromkeys(("pacman", "dnf", "brew", "uv", "pipx"), "yt-dlp"),
        find_ytdlp,
        ages=True,
    ),
    "spotdl": Program(
        "Spotify, playlists and the login of YouTube Music, and recommendations",
        "https://spotdl.readthedocs.io/en/latest/installation.html",
        {"uv": "spotdl", "pipx": "spotdl"},
        find_spotdl,
        ages=True,
        title="spotDL",
    ),
    "ffmpeg": Program(
        "converting new songs, and reading their length",
        "https://ffmpeg.org/download.html",
        {"winget": "Gyan.FFmpeg", "dnf": "ffmpeg-free"}
        | dict.fromkeys(("pacman", "apt", "zypper", "brew"), "ffmpeg"),
        find_ffmpeg,
        title="FFmpeg",
    ),
}
"""The yt-dlp of apt is left out: it is often too old for YouTube."""


@dataclass(frozen=True)
class Choice:
    """Something that is off until the user wants it.

    Attributes:
        sends: What goes where, in one sentence.
        read: Whether it is on (None: never decided). Raises `MusicctlError` where it cannot be had.
        write: Turns it on or off.
    """

    question: str
    sends: str
    read: Callable[[MusicConfig], bool | None]
    write: Callable[[MusicConfig, bool], object]


def _setting(key: tuple[str, ...], on: Any, off: Any) -> Callable[[MusicConfig, bool], object]:
    def write(cfg: MusicConfig, wanted: bool) -> object:
        path = cfg.path or resolve_config_path()
        return rewrite(cfg, path, lambda text: set_key(text, key, on if wanted else off))

    return write


_TELLS = (
    "YouTube Music is told the names of a few songs that you play, and the genres and artists that you like."
)
CHOICES = {
    "count_plays": Choice(
        "Count what you play, all the time?",
        "It stays on this computer, unless you set up ListenBrainz or Last.fm.",
        lambda cfg: timers.status(cfg, "watch").enabled,
        lambda cfg, on: timers.enable(cfg, "watch") if on else timers.disable(cfg, "watch"),
    ),
    "daily": Choice(
        "Make a playlist with recommendations for each day?",
        _TELLS,
        lambda cfg: {"auto": True, "off": False}.get(daily.settings(cfg).daily),
        _setting(("recommend", "daily"), "auto", "off"),
    ),
    "recommendations": Choice(
        "Show songs on Home that you do not have yet?",
        _TELLS,
        suggestions.allowed,
        _setting(("recommend", "suggestions"), True, False),
    ),
}


def install_steps(packages: dict[str, str]) -> list[str]:
    """
    The commands that install a program here, one after the other (none: no way is known).

    `packages` has its name for each of `INSTALLERS`. When only `TOOLS` have it, the steps before
    the last get the tool, which may need another one itself.
    """
    if command := _install_command(packages):
        return [command]
    for tool, its_packages in TOOLS.items():
        if tool in packages and (first := install_steps(its_packages)):
            return [*first, INSTALLERS[tool].format(packages[tool])]
    return []


def asks(steps: list[str]) -> str:
    """The first of `install_steps` that asks for a password, so that only the user can start it ("": none does)."""
    return next((step for step in steps if step.split()[0] not in UNATTENDED), "")


def _install_command(packages: dict[str, str]) -> str:
    for installer, command in INSTALLERS.items():
        if installer in packages and find_program(installer):
            return command.format(packages[installer])
    return ""


def programs() -> list[dict[str, Any]]:
    """Each program: whether it is there, what it is for, and how to get it."""
    found = []
    for name, program in PROGRAMS.items():
        try:
            path = program.find()
        except MusicctlError:
            path = ""
        steps = [] if path else install_steps(program.packages)
        found.append(
            {
                "name": name,
                "title": program.title or name,
                "found": bool(path),
                "purpose": program.purpose,
                "steps": steps,
                "installs": bool(steps) and not asks(steps),
                "update": update_command(path, program.packages) if path and program.ages else None,
                "page": program.page,
            }
        )
    return found


def choices(cfg: MusicConfig) -> list[dict[str, Any]]:
    """Each choice, whether it is on, and why it cannot be had here ("" when it can)."""
    found = []
    for name, choice in CHOICES.items():
        on, problem = None, ""
        try:
            on = choice.read(cfg)
        except MusicctlError as exc:
            problem = str(exc)
        found.append(
            {"name": name, "on": on, "question": choice.question, "sends": choice.sends, "problem": problem}
        )
    return found


def look_for_songs(cfg: MusicConfig, raw: str | Path) -> dict[str, Any]:
    """
    How many songs are in a folder and those inside it, without those of the library.

    Raises:
        UsageError: If there is no such folder.
    """
    folder = expand_path(raw)
    if not folder.is_dir():
        raise UsageError(f"There is no folder {folder}.")
    sizes = [
        path.stat().st_size for path in songs_in(folder, (cfg.tracks_dir, cfg.playlists_dir, cfg.state_dir))
    ]
    return {"folder": str(folder), "songs": len(sizes), "size": sum(sizes)}


def find_artists(name: str) -> list[str]:
    """The artists that YouTube Music, which is told `name`, has for it."""
    found: list[str] = run_json_helper(HELPERS_DIR / "ytm_artists.py", name, what="YouTube Music")
    return found


def state(ctx: EvalContext) -> dict[str, Any]:
    """Everything that the pages of the setup show."""
    cfg = ctx.cfg
    songs, playlists = folders.look(cfg)
    music = places.music()
    suggested = music / FOLDER
    return {
        "needed": not folders.is_set_up(cfg) and not songs.items,
        "library": {"songs": asdict(songs), "playlists": asdict(playlists)},
        "suggested": {"folder": str(suggested), "free": free_space(suggested)},
        "found": [look_for_songs(cfg, music)] if music.is_dir() else [],
        "programs": programs(),
        "logins": [asdict(account_status(cfg, service)) for service in SERVICES],
        "choices": choices(cfg),
        "taste": offered(ctx),
    }
