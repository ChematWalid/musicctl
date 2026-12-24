"""Finding and running the programs that download, with the real ones where they are installed. No network."""

from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import sys
import threading
import venv
import wave
import zipfile
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from musicctl.app import open_app
from musicctl.core import jobs
from musicctl.core.config import MusicConfig
from musicctl.download.probe import probe_audio
from musicctl.download.spotdl_env import find_spotdl, spotdl_python
from musicctl.download.tools import find_bin, find_ytdlp
from musicctl.download.ytdlp import download_via_ytdlp
from musicctl.errors import MusicctlError, UsageError
from musicctl.health.binaries import BinariesCheck
from musicctl.platform import players, programs
from musicctl.platform.programs import SPOTDL_PROGRAMS, find_program
from musicctl.platform.windows import programs as windows_programs
from musicctl.services import setup
from musicctl.services.control import start
from musicctl.services.control.start import play_in_background
from musicctl.services.place import Place
from musicctl.services.player import choose_player
from tests.conftest import REAL_PATH, silent

UV = shutil.which("uv")
REAL_REGISTRY = windows_programs._registered
REAL_FOLDERS = windows_programs.FOLDERS
SCRIPTS = "Scripts" if sys.platform == "win32" else "bin"


@pytest.fixture
def wheel(tmp_path: Path) -> Path:
    """A package with the programs `spotdl` and `yt-dlp`, which do nothing."""
    path = tmp_path / "spotdl-1.0-py3-none-any.whl"
    info = "spotdl-1.0.dist-info"
    files = {
        "spotdl.py": "def main(): pass\n",
        f"{info}/METADATA": "Metadata-Version: 2.1\nName: spotdl\nVersion: 1.0\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{info}/entry_points.txt": "[console_scripts]\nspotdl = spotdl:main\nyt-dlp = spotdl:main\n",
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
        archive.writestr(f"{info}/RECORD", "".join(f"{name},,\n" for name in [*files, f"{info}/RECORD"]))
    return path


def is_python_of(python: str, package: str) -> bool:
    return subprocess.run([python, "-c", f"import {package}"], check=False).returncode == 0


@pytest.mark.skipif(UV is None, reason="uv is not installed")
def test_the_python_of_a_spotdl_that_uv_installed(wheel: Path) -> None:
    """uv does not put it on the PATH."""
    subprocess.run(
        [UV or "", "tool", "install", "--offline", "--python", sys.executable, str(wheel)],
        check=True,
        env={name: value for name, value in os.environ.items() if not name.startswith("UV_")}
        | {"PATH": REAL_PATH, "UV_CACHE_DIR": str(wheel.parent / "cache")},
    )
    assert Path(find_spotdl()).stem == "spotdl"
    assert is_python_of(spotdl_python(), "spotdl")
    assert Path(find_ytdlp()).stem == "yt-dlp"


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere it is the same `#!`")
def test_the_python_of_a_spotdl_that_pip_installed(
    wheel: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "Zoë's Python"
    venv.create(home, with_pip=True)
    python = home / SCRIPTS / "python.exe"
    subprocess.run([python, "-m", "pip", "install", "--no-index", str(wheel)], check=True)
    monkeypatch.setenv("PATH", str(home / SCRIPTS))
    assert is_python_of(spotdl_python(), "spotdl")


def install(folder: Path, name: str) -> Path:
    """A program `name` in `folder`, which does nothing."""
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / (f"{name}.exe" if sys.platform == "win32" else name)
    program.write_bytes(b"#!/bin/sh\n")
    program.chmod(0o755)
    return program


@pytest.mark.parametrize("name", ["mpv", "vlc", "yt-dlp", "ffmpeg", "ffprobe", "uv", "deno", "spotdl"])
def test_a_program_that_comes_while_musicctl_runs_is_found(name: str) -> None:
    """uv and pipx put it there; the PATH of a desktop session often lacks that folder."""
    assert find_program(name) is None
    program = install(Path.home() / ".local/bin", name)
    assert Path(find_program(name) or "") == program
    before = os.environ["PATH"]
    assert find_program(name) and os.environ["PATH"] == before, "it is added once"


def test_a_program_in_the_current_folder_is_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Such as in Downloads, where anybody may have put one. Neither do the programs that musicctl starts."""
    monkeypatch.chdir(install(tmp_path / "Downloads", "yt-dlp").parent)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    with pytest.raises(MusicctlError, match="not installed"):
        find_ytdlp()
    look = "import shutil; print(shutil.which('yt-dlp'))"
    seen = subprocess.run([sys.executable, "-c", look], check=True, capture_output=True, encoding="utf-8")
    assert seen.stdout.strip() == "None"


@pytest.mark.skipif(
    sys.platform == "win32", reason="there the folders are those of the user and of administrators"
)
def test_a_folder_that_everybody_can_write_to_is_left_out() -> None:
    folder = install(Path.home() / ".local/bin", "mpv").parent
    folder.chmod(0o777)
    assert find_program("mpv") is None


def test_the_programs_that_another_one_starts_are_found_by_that_one_too() -> None:
    folder = Path.home() / ".local/bin"
    install(folder, "yt-dlp")
    find_ytdlp()
    ffmpeg = install(folder, "ffmpeg")
    find_ytdlp()
    look = "import shutil; print(shutil.which('ffmpeg'))"
    seen = subprocess.run([sys.executable, "-c", look], check=True, capture_output=True, encoding="utf-8")
    assert Path(seen.stdout.strip()) == ffmpeg


def test_a_gui_that_the_menu_started_finds_what_is_there() -> None:
    """Its musicctl has the short PATH of the desktop session."""
    install(Path.home() / ".local/bin", "spotdl")
    command = [sys.executable, "-m", "musicctl", "--json", "setup"]
    environment = os.environ | {"PATH": str(Path.home() / "nothing")}
    done = subprocess.run(command, env=environment, check=True, capture_output=True, encoding="utf-8")
    programs = {it["name"]: it["found"] for it in json.loads(done.stdout)["data"]["programs"]}
    assert programs["spotdl"] and not programs["mpv"]


def test_without_a_player_the_way_to_one_is_told(cfg: MusicConfig) -> None:
    with pytest.raises(UsageError) as told:
        choose_player(cfg)
    assert str(told.value) == "No player is installed. Install mpv to play music here."
    assert told.value.action == "install_programs"
    install(Path.home() / ".local/bin", "mpv")
    assert choose_player(cfg) == "mpv"


def test_a_player_that_cannot_play_in_the_background_leads_to_one_that_can(
    cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As on Windows, where VLC may be all that there is."""
    monkeypatch.setattr(start, "ONLY_MPV", True)
    folder = Path.home() / ".local/bin"
    install(folder, "vlc")
    song = Place(())
    with pytest.raises(UsageError, match="only mpv can") as told:
        play_in_background(cfg, "vlc", song)
    assert told.value.action == "install_programs"
    install(folder, "mpv")
    with pytest.raises(UsageError) as told:
        play_in_background(cfg, "vlc", song)
    assert told.value.action == "edit_settings"


def test_doctor_and_setup_say_the_same(cfg: MusicConfig) -> None:
    """The yt-dlp that came with spotDL is as good as one of its own."""

    def missing() -> set[str]:
        found = [it for it in BinariesCheck().run(open_app(cfg)) if it.severity == "error"]
        assert {it.action for it in found} <= {"install_programs"}
        said = {it["name"] for it in setup.programs() if not it["found"]}
        assert said == {it.message.partition(" ")[0] for it in found}
        return said

    assert missing() == {"mpv", "yt-dlp", "spotdl", "ffmpeg"}
    install(Path(SPOTDL_PROGRAMS).expanduser(), "yt-dlp")
    install(Path.home() / ".local/bin", "spotdl")
    install(Path.home() / ".local/bin", "ffmpeg")
    assert missing() == {"mpv", "ffmpeg"}, "yt-dlp also needs its ffprobe"
    install(Path.home() / ".local/bin", "ffprobe")
    assert missing() == {"mpv"}


def test_the_length_of_a_song_needs_no_program(tmp_path: Path) -> None:
    silent(tmp_path / "Juno - Harbour.wav", 3)
    assert probe_audio(tmp_path / "Juno - Harbour.wav") == ("Juno - Harbour", 3)


@pytest.fixture
def registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """What the registry says; the folders of Windows are in `tmp_path`."""
    known: dict[str, str] = {}
    monkeypatch.setattr(windows_programs, "_registered", lambda key, name="": known.get(f"{key}:{name}", ""))
    for name in ("LOCALAPPDATA", "ProgramFiles", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setattr(windows_programs, "FOLDERS", REAL_FOLDERS)
    monkeypatch.setattr(programs, "program_folders", windows_programs.program_folders)
    return known


@pytest.mark.parametrize(
    "folder",
    [
        "LOCALAPPDATA/Microsoft/WinGet/Links",
        "ProgramFiles/WinGet/Links",
        "ProgramFiles/MPV Player",
        "ProgramFiles/VideoLAN/VLC",
        "USERPROFILE/.local/bin",
    ],
)
def test_the_folders_of_the_installers_of_windows(
    registry: dict[str, str], tmp_path: Path, folder: str
) -> None:
    program = install(tmp_path / folder, "it")
    assert Path(find_program("it") or "") == program


@pytest.mark.parametrize("key", windows_programs.PATHS)
def test_a_folder_that_winget_adds_to_the_path(registry: dict[str, str], tmp_path: Path, key: str) -> None:
    """It does so where it cannot make links."""
    program = install(tmp_path / "LOCALAPPDATA/ffmpeg/bin", "ffprobe")
    assert find_program("ffprobe") is None
    registry[f"{key}:Path"] = r"relative;%LOCALAPPDATA%/ffmpeg/bin;C:\gone"
    assert Path(find_program("ffprobe") or "") == program


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere a path has no backslashes")
@pytest.mark.parametrize("name", ["mpv", "vlc"])
def test_a_player_in_a_folder_of_its_own_choice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    """The real registry, as the installers write it."""
    import winreg

    monkeypatch.setattr(windows_programs, "_registered", REAL_REGISTRY)
    program = install(tmp_path / "My players", name)
    monkeypatch.setenv("PATH", str(tmp_path))
    key = rf"Software\Classes\Applications\{name}.exe\shell\open\command"
    winreg.SetValue(winreg.HKEY_CURRENT_USER, key, winreg.REG_SZ, f'"{program}" "%1"')
    try:
        assert Path(find_program(name) or "") == program
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


@pytest.fixture
def song(tmp_path: Path) -> Iterator[str]:
    """The address of a second of silence."""
    folder = tmp_path / "server"
    folder.mkdir()
    with wave.open(str(folder / "song.wav"), "wb") as file:
        file.setparams((1, 2, 8000, 8000, "NONE", ""))
        file.writeframes(bytes(16000))
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(folder))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}/song.wav"
        server.shutdown()


@pytest.mark.skipif(
    not (shutil.which("yt-dlp") and shutil.which("ffmpeg")), reason="yt-dlp and ffmpeg are not installed"
)
def test_a_real_ytdlp_tells_where_it_put_a_song(
    cfg: MusicConfig, song: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", REAL_PATH)
    seen: list[float] = []
    found = download_via_ytdlp(song, cfg, "Björk", "雪 “Live”: 1/2?", on_progress=lambda p, _: seen.append(p))
    assert found.path.is_file() and found.path.parent == cfg.tracks_dir
    assert found.path.stem.startswith("Björk - 雪 “Live”") and found.duration == 1
    assert seen[-1] == 100.0
    assert not list(cfg.tracks_dir.glob(".musicctl-*"))


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere the current folder is not searched")
@pytest.mark.parametrize("name", ["ffmpeg", "mpv"], ids=["through jobs.run", "through players.start"])
def test_windows_starts_the_program_of_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """With another one of its name in the current folder. `whoami` prints `computer\\user`, `hostname` has no `\\`."""
    system = Path(os.environ["SYSTEMROOT"], "System32")
    for folder, program in (("path", "whoami.exe"), ("Downloads", "hostname.exe")):
        (tmp_path / folder).mkdir()
        shutil.copy(system / program, tmp_path / folder / f"{name}.exe")
    monkeypatch.setenv("PATH", str(tmp_path / "path"))
    monkeypatch.chdir(tmp_path / "Downloads")
    if name == "ffmpeg":
        said = jobs.run([find_bin(name)], capture_output=True, errors="replace").stdout
    else:
        with (tmp_path / "said.txt").open("wb") as output:
            assert players.start([name], dict(os.environ), tmp_path, output).wait(60) == 0
        said = (tmp_path / "said.txt").read_text(encoding="utf-8", errors="replace")
    assert "\\" in said
