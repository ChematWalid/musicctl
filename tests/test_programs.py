"""Finding and running the programs that download, with the real ones where they are installed. No network."""

from __future__ import annotations

import functools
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

from musicctl.core.config import MusicConfig
from musicctl.download.spotdl_env import find_spotdl, spotdl_python
from musicctl.download.tools import find_ytdlp
from musicctl.download.ytdlp import download_via_ytdlp
from musicctl.platform.programs import complete_path
from tests.conftest import REAL_PATH

UV = shutil.which("uv")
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


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere nothing has to be added")
def test_a_program_that_winget_has_just_installed_is_found(tmp_path: Path) -> None:
    links = Path(os.environ["LOCALAPPDATA"], "Microsoft/WinGet/Links")
    links.mkdir(parents=True)
    (links / "ffprobe.exe").write_bytes(b"x")
    assert shutil.which("ffprobe") is None
    complete_path()
    before = os.environ["PATH"]
    complete_path()
    assert shutil.which("ffprobe") and os.environ["PATH"] == before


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
