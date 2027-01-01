"""A made-up GitHub on this computer, and a Tarab that a made-up uv installed."""

from __future__ import annotations

import hashlib
import io
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from json import dumps, loads
from pathlib import Path
from typing import Any

from tarab import __version__
from tests.conftest import REAL_PATH, executable

NEW = "99.0.0"
WHEEL = f"musicctl-{NEW}-py3-none-any.whl"
"""uv still knows the package by its former name."""
GUI = f"tarab-gui-{NEW}-{platform.machine()}-linux"
SETUP = f"tarab-{NEW}-windows-setup.exe"
REPOSITORY = "/ChematWalid/musicctl/releases"
INSTALL = 'cp tarab-gui "$HOME/.local/bin/tarab-gui"'
PROGRAMS = ("sh", "cp", "git")
"""Of the real ones, only these are found in the tests."""


def packed(install: str = INSTALL, version: str = NEW, name: str = GUI) -> bytes:
    """The archive with a GUI that can only say its version."""
    out = io.BytesIO()
    texts = {"tarab-gui": f"echo tarab-gui {version}", "install.sh": install}
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for file, does in texts.items():
            text = f"#!/bin/sh\n{does}\n".encode()
            info = tarfile.TarInfo(f"{name}/{file}")
            info.size, info.mode = len(text), 0o755
            archive.addfile(info, io.BytesIO(text))
    return out.getvalue()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class GitHub:
    """
    What it has can be changed at any time.

    Attributes:
        about: What it says of the newest release besides its files.
        files: Those of the release.
        older: The notes of the releases before it, by version.
        sent: What it sends instead of one of `files`.
        sums: What `SHA256SUMS` has instead of the true checksums.
        asked: The paths and the headers of all requests.
        leads_to: Where it sends everybody on to ("": nowhere).
    """

    def __init__(self) -> None:
        self.about: dict[str, Any] = {
            "tag_name": f"v{NEW}",
            "draft": False,
            "prerelease": False,
            "published_at": "2027-01-10T08:00:00Z",
            "body": "## New\r\n\r\n- A **song**\x1b[31m\u202e",
        }
        self.files = {WHEEL: b"wheel", f"{GUI}.tar.gz": packed(), SETUP: b"setup"}
        self.older = {__version__: "What this one\r\nbrought"}
        self.sent: dict[str, bytes] = {}
        self.sums: dict[str, str] = {}
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.leads_to = ""

    def assets(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "size": len(data), "digest": f"sha256:{sha256(data)}"}
            for name, data in self.files.items()
        ]

    def answer(self, path: str) -> bytes | None:
        if path == f"/repos{REPOSITORY}/latest":
            return dumps({"assets": self.assets(), **self.about}).encode()
        folder, _, name = path.rpartition("/")
        if folder == f"/repos{REPOSITORY}/tags" and name[1:] in self.older:
            about = {"tag_name": name, "body": self.older[name[1:]], "assets": []}
            return dumps({**self.about, **about}).encode()
        if folder != f"{REPOSITORY}/download/{self.about['tag_name']}":
            return None
        if name == "SHA256SUMS":
            sums = {it: sha256(data) for it, data in self.files.items()} | self.sums
            return "".join(f"{digest}  {it}\n" for it, digest in sums.items()).encode()
        return self.sent.get(name, self.files.get(name))

    @property
    def names(self) -> list[str]:
        """What was asked for, without the folders."""
        return [path.rpartition("/")[2] for path, _headers in self.asked]


@contextmanager
def serving(github: GitHub) -> Iterator[str]:
    """Answers inside the block, at the address that it gives."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            github.asked.append((self.path, dict(self.headers.items())))
            data = github.answer(self.path)
            self.send_response(302 if github.leads_to else 404 if data is None else 200)
            if github.leads_to:
                self.send_header("Location", github.leads_to)
            self.send_header("Content-Length", str(len(data or b"")))
            self.end_headers()
            self.wfile.write(data or b"")

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def script(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    executable(path)


class Computer:
    """
    A made-up user with an old Tarab.

    Attributes:
        programs: The folder with all programs that are found.
        tools: Where the made-up uv has its environments.
    """

    def __init__(self, folder: Path) -> None:
        self.programs, self.tools = folder / "programs", folder / "tools"
        self.environment, self.links = self.tools / "musicctl", Path.home() / ".local/bin"
        self.gui = self.links / "tarab-gui"
        for made in (self.programs, self.environment / "bin", self.links):
            made.mkdir(parents=True)
        for name in PROGRAMS:
            if real := shutil.which(name, path=REAL_PATH):
                (self.programs / name).symlink_to(real)
        uv = Path(__file__).with_name("fake_uv.py").read_text(encoding="utf-8")
        script(self.programs / "uv", f"#!{sys.executable}\n{uv}")
        script(self.environment / "bin/tarab", "#!/bin/sh\necho tarab old\n")
        script(self.gui, "#!/bin/sh\necho tarab-gui old\n")
        (self.links / "tarab").symlink_to(self.environment / "bin/tarab")
        self.receipt()

    def receipt(self, itself: str = 'path = "/old.whl"', more: str = "") -> None:
        """What uv noted about the installation."""
        text = (
            f'[tool]\nrequirements = [{{ name = "musicctl", {itself} }}, {{ name = "idna", specifier = ">=3" }}]\n'
            f'python = "3.13"\n{more}\n'
            f'entrypoints = [{{ name = "tarab", install-path = "{self.links / "tarab"}" }}]\n'
        )
        (self.environment / "uv-receipt.toml").write_text(text, encoding="utf-8")

    def gui_is(self, version: str) -> None:
        """Another GUI is installed."""
        script(self.gui, f"#!/bin/sh\necho tarab-gui {version}\n")

    @property
    def uv_was_told(self) -> list[str]:
        """The words after `uv`."""
        found: list[str] = loads((self.programs / "uv.json").read_text(encoding="utf-8"))
        return found

    @property
    def versions(self) -> tuple[str, str]:
        """What the command and the GUI say."""
        said = [
            subprocess.run([program], check=True, capture_output=True, encoding="utf-8").stdout.split()[1]
            for program in (self.links / "tarab", self.gui)
        ]
        return said[0], said[1]

    @property
    def left_over(self) -> list[str]:
        """What is beside and in the environment only during an update."""
        return [it.name for it in (*self.tools.iterdir(), *self.environment.iterdir()) if "update" in it.name]
