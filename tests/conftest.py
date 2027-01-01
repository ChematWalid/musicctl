"""Shared fixtures: an isolated sandbox library with a config pointing at it."""

from __future__ import annotations

import ctypes
import io
import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import HTTPServer
from pathlib import Path
from typing import Any

import pytest

from tarab.cli import main
from tarab.commands import sync
from tarab.core import config as config_module
from tarab.core.config import MusicConfig, load_config
from tarab.errors import TarabError
from tarab.platform import folders as places
from tarab.platform.windows import programs as windows_programs
from tarab.services.player import started_players
from tests import HOME, REAL_HOME, of_home
from tests.fakes import FakeServer
from tests.no_system_programs import network, sitecustomize

if sys.platform == "win32":
    from tarab.platform.windows import timers as windows_timers

if sys.platform == "win32" and not sys.flags.utf8_mode:
    pytest.exit("Set PYTHONUTF8=1: the files of the tests are UTF-8.", returncode=2)

GIT_BASH = Path(shutil.which("git") or "git").parents[1] / "bin/bash.exe" if sys.platform == "win32" else None
REAL_MPV = shutil.which("mpv")
REAL_PATH = os.environ.get("PATH", "")
OTHER_PLAYERS = "the media controls of Windows have tests of their own"
TIMERS = "the Task Scheduler has tests of its own"
MODES = "Windows has no such permissions"
NAMES = ("Alpha - One", "Beta - Two", "Gamma - Three")
SONG_SECONDS = 100
HUNG_SECONDS = 120.0
TEST_DRIVE = "TARAB_TEST_DRIVE"
XDG = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR")
OF_THE_USER = sitecustomize.OF_THE_USER
EVERYONE = "*S-1-1-0"
TO_CHANGE_IT = "(OI)(CI)(WD,AD,DC,DE)"
"""For `icacls`: to write, add and delete, in a folder and all that is in it."""


def wait_for[T](found: Callable[[], T], alive: Callable[[], bool] = lambda: True) -> T:
    """
    What `found` returns, once that is something; fails when the process that it waits for is not `alive`.

    No test may expect a new process within some seconds: it reads its program from the disk first, and on
    a busy computer that took more than 20. `HUNG_SECONDS` is only for one that lives and never answers.

    `alive` is asked first: it may do its work and end in between.
    """
    deadline = time.monotonic() + HUNG_SECONDS
    while True:
        lives = alive()
        if result := found():
            return result
        assert lives, "it ended before"
        assert time.monotonic() < deadline, "it hangs"
        time.sleep(0.05)


def on_linux(reason: str) -> pytest.MarkDecorator:
    """A test that is about Linux, or about what Tarab cannot do on Windows yet."""
    return pytest.mark.skipif(sys.platform == "win32", reason=reason)


def no_task_scheduler(*_: object) -> str:
    """No test may see or change the tasks of who runs it."""
    raise TarabError("There is no Task Scheduler in the tests.")


def lyrics_if_asked_for(cfg: MusicConfig) -> bool:
    """A sync looks for lyrics of its new songs on the internet unless it is told not to; in the tests only if it is."""
    return bool(cfg.section("lyrics").get("after_sync", False))


def read_time_zone() -> None:
    """Make `TZ` count for this process, after a change of it. Python's own `tzset` is missing on Windows."""
    if sys.platform == "win32":
        ctypes.CDLL("ucrtbase")._tzset()
    else:
        time.tzset()


@contextmanager
def second_drive(first: Path) -> Iterator[Path]:
    """
    A new folder on another drive than `first`.

    Linux has one in memory. The workflow for Windows makes one and names it in `TEST_DRIVE`; then it has to work.
    """
    drive = Path(os.environ.get(TEST_DRIVE, "/dev/shm"))
    another = drive.is_dir() and drive.stat().st_dev != first.stat().st_dev
    assert another or TEST_DRIVE not in os.environ, f"{drive} is no second drive"
    if not another:
        pytest.skip("needs a second drive")
    folder = Path(tempfile.mkdtemp(dir=drive, prefix="tarab-test-"))
    try:
        yield folder
    finally:
        shutil.rmtree(folder)


@contextmanager
def closed(folder: Path) -> Iterator[None]:
    """Nobody may change what is in `folder`, which a test has made."""
    if sys.platform != "win32":
        folder.chmod(0o500)
        yield
        folder.chmod(0o700)
        return
    icacls = [str(Path(os.environ["SYSTEMROOT"], "System32", "icacls.exe")), str(folder)]
    subprocess.run([*icacls, "/deny", f"{EVERYONE}:{TO_CHANGE_IT}"], check=True, capture_output=True)
    try:
        yield
    finally:
        subprocess.run([*icacls, "/remove:d", EVERYONE], check=True, capture_output=True)


def private(path: Path) -> bool:
    """Whether only the user may read `path`; on Windows that is so for the whole profile."""
    return sys.platform == "win32" or stat.S_IMODE(path.stat().st_mode) & 0o77 == 0


def executable(script: Path) -> None:
    """Make a script with `#!` a program, on Windows with a `.cmd` beside it."""
    script.chmod(0o755)
    if sys.platform == "win32":
        text = script.read_text(encoding="utf-8")
        script.write_text(text, encoding="utf-8", newline="\n")
        interpreter = text.partition("\n")[0].removeprefix("#!")
        run = GIT_BASH if interpreter == "/bin/sh" else interpreter
        script.with_name(f"{script.name}.cmd").write_text(
            f'@"{run}" "%~dp0{script.name}" %*\n', encoding="utf-8"
        )


OF_THE_TESTS = tuple(
    folder.resolve() for folder in (Path(__file__).parents[1], Path(sys.prefix), Path(tempfile.gettempdir()))
)
"""What may be written although it can be in the real home. Windows can give a folder by its short name."""
CHANGES = ("open", "os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.link", "os.symlink", "shutil.rmtree")


class Guard:
    """Refuses, while tests run, to change the real home, and to start a program that would know it."""

    on = False

    def __call__(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.on:
            return
        if event == "subprocess.Popen":
            home = (os.environ if args[3] is None else args[3]).get(HOME)
            if home is None or Path(os.fsdecode(home)) == REAL_HOME:
                pytest.fail(f"A test starts {args[0]} with the real home")
        elif event in CHANGES and not (event == "open" and self._reads(args)):
            for path in args[:2]:
                if isinstance(path, str | bytes | os.PathLike) and self._is_real(Path(os.fsdecode(path))):
                    pytest.fail(f"A test changes {os.fsdecode(path)}")

    @staticmethod
    def _reads(args: tuple[Any, ...]) -> bool:
        return isinstance(args[0], int) or not (args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)

    @staticmethod
    def _is_real(path: Path) -> bool:
        path = path if path.is_absolute() else Path.cwd() / path
        ours = "__pycache__" in path.parts or any(path.is_relative_to(folder) for folder in OF_THE_TESTS)
        return path.is_relative_to(REAL_HOME) and not ours


GUARD = Guard()
sys.addaudithook(lambda event, args: GUARD(event, args))
sys.addaudithook(network.refuse)


def pytest_collection_finish() -> None:
    """From here on; the modules of the tests look for real programs when they are imported."""
    GUARD.on = True


def pytest_sessionfinish() -> None:
    """What pytest itself still writes is none of a test."""
    GUARD.on = False


@pytest.fixture(autouse=True)
def isolate_from_real_library(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """
    Guarantee no test can touch the user's real library, state, or players, or asks the network.

    HOME points at an empty temp dir, the default config path is redirected there, and
    player binaries are hidden from PATH lookups. It is no `monkeypatch`, whose `undo` in a test would end it.

    Windows has the home in `USERPROFILE`. `XDG_CONFIG_HOME` says where the real music is. Nobody has to find
    the Task Scheduler. The registry and the folders for all users know the real programs, also for Tarab in a
    process of its own: `sitecustomize.py` is for that. `XDG_RUNTIME_DIR` leads to running players and the session
    bus.
    """
    fake_home = tmp_path_factory.mktemp("home")
    attempts = fake_home.with_name(f"{fake_home.name}-asked-the-network")
    with pytest.MonkeyPatch.context() as isolation:
        for name, value in of_home(fake_home).items():
            isolation.setenv(name, value)
        isolation.setenv(network.ATTEMPTS, str(attempts))
        isolation.setenv("PYTHONPATH", str(Path(sitecustomize.__file__).parent))
        isolation.setattr(config_module, "DEFAULT_CONFIG_PATH", fake_home / "missing-config.toml")
        isolation.setattr(config_module, "LEGACY_CONFIG_PATH", fake_home / "missing-legacy.toml")
        isolation.setenv("PATH", "/nonexistent")
        isolation.setattr(sync, "lyrics_after_sync", lyrics_if_asked_for)
        isolation.setattr(windows_programs, "_registered", lambda key, name="": "")
        isolation.setattr(windows_programs, "FOLDERS", OF_THE_USER)
        if sys.platform == "win32":
            isolation.setattr(places, "music", lambda: fake_home / "Music")
            isolation.setattr(places, "TRACKS", "~/Music/Tarab/Tracks")
            isolation.setattr(places, "PLAYLISTS", "~/Music/Tarab/Playlists")
            isolation.setattr(places, "STATE", "~/AppData/Local/tarab")
            isolation.setattr(windows_timers, "_ask", no_task_scheduler)
        for name in (*XDG, "DBUS_SESSION_BUS_ADDRESS", "CLIAMP_CONFIG_DIR"):
            isolation.delenv(name, raising=False)
        isolation.setattr("sys.stdin", io.StringIO(""))
        yield
    asked = attempts.read_text(encoding="utf-8") if attempts.exists() else ""
    assert not asked, f"The test asked the network:\n{asked}"


@pytest.fixture(autouse=True)
def log_level() -> Iterator[None]:
    """What a command logs in one test (`-q`, a sync) must not change what the tests after it see."""
    loggers = logging.getLogger(), logging.getLogger("tarab")
    before = [logger.level for logger in loggers]
    yield
    for logger, level in zip(loggers, before, strict=True):
        logger.setLevel(level)


@pytest.fixture
def sandbox(tmp_path: Path) -> Path:
    """Create Tracks/, Playlists/, state/ and a config.toml under `tmp_path`."""
    tracks = tmp_path / "Tracks"
    tracks.mkdir()
    for name in ("Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four"):
        (tracks / f"{name}.mp3").write_bytes(b"ID3fake-" + name.encode())
    (tmp_path / "Playlists").mkdir()
    (tmp_path / "config.toml").write_text(
        f"""
[paths]
tracks_dir = "{tracks.as_posix()}"
playlists_dir = "{(tmp_path / "Playlists").as_posix()}"
state_dir = "{(tmp_path / "state").as_posix()}"

[sync]
link_mode = "hardlink"
mpd_playlists_dir = "{(tmp_path / "mpd").as_posix()}"
""",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def cfg(sandbox: Path) -> MusicConfig:
    """Loaded `MusicConfig` for the sandbox library."""
    return load_config(sandbox / "config.toml")


@pytest.fixture
def fake() -> Iterator[tuple[FakeServer, str]]:
    """An in-process HTTP server recording requests; yields `(state, base_url)`."""
    state = FakeServer()
    httpd = HTTPServer(("127.0.0.1", 0), state.handler())
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


@pytest.fixture
def mix(sandbox: Path, cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """
    The playlist Mix of three silent songs, and mpv without the user's settings.

    The paths of sockets must be short.
    """
    if REAL_MPV is None:
        pytest.skip("needs mpv")
    bindir = sandbox / "bin"
    bindir.mkdir()
    if sys.platform == "win32":
        (bindir / "mpv.cmd").write_text(f'@"{REAL_MPV}" --no-config --ao=null %*\n', encoding="utf-8")
    else:
        (bindir / "mpv").write_text(f'#!/bin/sh\nexec {REAL_MPV} --no-config --ao=null "$@"\n')
        executable(bindir / "mpv")
    runtime = tempfile.mkdtemp(prefix="mc")
    monkeypatch.setenv("XDG_RUNTIME_DIR", runtime)
    monkeypatch.setenv("PATH", str(bindir))
    for name in NAMES:
        silent(sandbox / "Tracks" / f"{name}.mp3", SONG_SECONDS)
        song = str(sandbox / "Tracks" / f"{name}.mp3")
        assert main(["-c", str(sandbox / "config.toml"), "-q", "add", song, "-p", "Mix", "--at", "end"]) == 0
    yield sandbox
    for player in started_players(cfg):
        player.terminate()
    shutil.rmtree(runtime)


def silent(path: Path, seconds: float) -> None:
    """mpv looks at the content, not at the name."""
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 1, 8000, 0, "NONE", ""))
        f.writeframes(b"\x80" * int(8000 * seconds))
