"""Stands in for the releases of GitHub, on this computer only: one release, with the files of a folder.

Usage: python releases.py FOLDER VERSION PORT [--broken]

FOLDER has the files of VERSION, and `TARAB_RELEASES=http://127.0.0.1:PORT` makes Tarab ask here. The checksums
are those of the files. With `--broken` another file comes than the one that they belong to.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from functools import cached_property
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = "127.0.0.1"
REPOSITORY = "ChematWalid/musicctl"
SUMS = "SHA256SUMS"
NOTES = "## What is new\n\n- This version only exists to try an update.\n"
PUBLISHED = "2027-01-10T08:00:00Z"
NAMES = ("tarab", "musicctl")
WHEELS = tuple(f"{name}-{{}}-py3-none-any.whl" for name in NAMES)
ARCHIVES = tuple(f"{name}-gui-{{}}-x86_64-linux.tar.gz" for name in NAMES)
FILES = (*(f"{name}-{{}}-windows-setup.exe" for name in NAMES), *WHEELS, *ARCHIVES)
"""The names of the files of a version. A release that is tried has those of its system only."""


@dataclass(frozen=True)
class Release:
    """The release `version`, whose files are in `folder`."""

    folder: Path
    version: str
    broken: bool = False

    @cached_property
    def files(self) -> dict[str, bytes]:
        """What belongs to the release, with the checksums."""
        paths = [self.folder / name.format(self.version) for name in FILES]
        found = {path.name: path.read_bytes() for path in paths if path.is_file()}
        if not found:
            raise FileNotFoundError(f"{self.folder} has no file of Tarab {self.version}")
        sums = "".join(f"{sha256(data)}  {name}\n" for name, data in found.items())
        return found | {SUMS: sums.encode()}

    def answer(self, path: str, base: str) -> bytes | None:
        """What comes for `path` from the server at `base`, if there is something."""
        about = f"/repos/{REPOSITORY}/releases"
        if path in (f"{about}/latest", f"{about}/tags/v{self.version}"):
            return json.dumps(self.described(base)).encode()
        folder, _, name = path.rpartition("/")
        if folder != f"/{REPOSITORY}/releases/download/v{self.version}" or name not in self.files:
            return None
        return self.sent(name, self.files[name])

    def sent(self, name: str, data: bytes) -> bytes:
        """The file, or one of the same size that is not it."""
        return data[:-1] + bytes([data[-1] ^ 1]) if self.broken and name != SUMS else data

    def described(self, base: str) -> dict[str, Any]:
        """The release as the API of GitHub gives it."""
        page = f"{base}/{REPOSITORY}/releases"
        return {
            "tag_name": f"v{self.version}",
            "name": f"v{self.version}",
            "html_url": f"{page}/tag/v{self.version}",
            "draft": False,
            "prerelease": False,
            "published_at": PUBLISHED,
            "body": NOTES,
            "assets": [
                {
                    "name": name,
                    "size": len(data),
                    "state": "uploaded",
                    "digest": f"sha256:{sha256(data)}",
                    "browser_download_url": f"{page}/download/v{self.version}/{name}",
                }
                for name, data in self.files.items()
            ],
        }


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def server(release: Release, port: int = 0) -> ThreadingHTTPServer:
    """A server that has `release` and nothing else, at a free port if `port` is 0."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            data = release.answer(self.path, f"http://{self.headers['Host']}")
            if data is None:
                self.send_error(404)
                return
            self.send_response(200)
            is_about = self.path.startswith("/repos/")
            self.send_header("Content-Type", "application/json" if is_about else "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return ThreadingHTTPServer((HERE, port), Handler)


def main() -> None:
    options = argparse.ArgumentParser(description="Stands in for the releases of GitHub.")
    options.add_argument("folder", type=Path)
    options.add_argument("version")
    options.add_argument("port", type=int)
    options.add_argument("--broken", action="store_true")
    asked = options.parse_args()
    release = Release(asked.folder, asked.version, asked.broken)
    print("Serves:", *release.files, flush=True)
    server(release, asked.port).serve_forever()


if __name__ == "__main__":
    main()
