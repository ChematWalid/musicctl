"""Updates a real musicctl of a made-up user from one version to the next, and this one is installed from a clone.

Usage: python try_update.py FILES VERSION FOLDER

FILES has the wheel and the archive of the GUI of the present version and of VERSION, which is newer. FOLDER is made: the
user lives in it, and the repository that stands in for GitHub is there too. The releases are those of `releases.py`.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from releases import FILES, HERE, REPOSITORY, Release, server
from set_version import set_version, version_of

SOURCES = Path(__file__).resolve().parents[1]
PORT = 48460
GITHUB = "https://github.com/"
NOBODY = ("-c", "user.name=Nobody", "-c", "user.email=nobody@localhost", "-c", "commit.gpgsign=false")
"""Git makes no commit without a name."""


@cache
def uv_folders() -> dict[str, str]:
    """Where uv of this user keeps what it downloaded, by the variables that say so."""
    kinds = {"UV_CACHE_DIR": "cache", "UV_PYTHON_INSTALL_DIR": "python"}
    ask = [(name, ["uv", kind, "dir"]) for name, kind in kinds.items()]
    return {
        name: subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
        for name, command in ask
    }


@dataclass(frozen=True)
class Computer:
    """What the user who lives in `home` has."""

    home: Path

    @property
    def gui(self) -> Path:
        return self.home / ".local/bin/musicctl-gui"

    @property
    def environment(self) -> dict[str, str]:
        """The variables of the user. What uv downloaded for others is not downloaded again."""
        known = {
            name: value for name, value in os.environ.items() if not name.startswith(("XDG_", "UV_TOOL_"))
        }
        own = {
            "HOME": str(self.home),
            "PATH": f"{self.gui.parent}{os.pathsep}{os.environ['PATH']}",
            "MUSICCTL_RELEASES": f"http://{HERE}:{PORT}",
        }
        return known | uv_folders() | own

    def run(self, *command: str) -> str:
        """The output of `command`, which has to succeed."""
        done = self.tried(*command)
        if done.returncode:
            raise RuntimeError(
                f"{' '.join(command)} ended with {done.returncode}: {done.stdout}{done.stderr}"
            )
        return done.stdout

    def tried(self, *command: str) -> subprocess.CompletedProcess[str]:
        """The same, and it may fail."""
        return subprocess.run(
            command, env=self.environment, cwd=self.home, capture_output=True, text=True, check=False
        )

    def install(self, files: Path, version: str, *package: str) -> None:
        """`package` (without one: the wheel) with uv, and the GUI from its archive."""
        _, wheel, archive = (files / name.format(version) for name in FILES)
        self.run("uv", "tool", "install", *(package or (str(wheel),)))
        with tarfile.open(archive) as packed:
            packed.extractall(self.home / "unpacked", filter="data")
        self.run(str(self.home / "unpacked" / archive.name.removesuffix(".tar.gz") / "install.sh"))
        self.has(version)

    def has(self, version: str) -> None:
        """Raises `RuntimeError` if the command or the GUI is of another version."""
        found = [self.run(program, "--version").split()[-1] for program in ("musicctl", str(self.gui))]
        if found != [version, version]:
            raise RuntimeError(f"The command and the GUI are {found} and not {version}")
        print("The command and the GUI are", version, flush=True)


@contextmanager
def releases(files: Path, version: str, *, broken: bool = False) -> Iterator[None]:
    """`version` is the newest release meanwhile."""
    with server(Release(files, version, broken), PORT) as stand_in:
        threading.Thread(target=stand_in.serve_forever, daemon=True).start()
        try:
            yield
        finally:
            stand_in.shutdown()


def git(folder: Path, *arguments: str) -> str:
    """The output of git in `folder`."""
    command = ["git", "-C", str(folder), *NOBODY, *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


def make_repository(folder: Path, version: str) -> str:
    """What GitHub would have: `main` with a commit more than here, which is the release `version`. Returns the one before."""
    subprocess.run(["git", "clone", "--quiet", "--no-local", str(SOURCES), str(folder)], check=True)
    git(folder, "checkout", "--quiet", "-B", "main")
    before = git(folder, "rev-parse", "HEAD")
    set_version(version, folder)
    git(folder, "commit", "--quiet", "--all", "--message", f"chore: version {version}")
    git(folder, "tag", f"v{version}")
    return before


def make_clone(computer: Computer, github: Path, commit: str) -> Path:
    """The clone of a user who was last there at `commit`. For the git of the user `github` is GitHub."""
    (computer.home / ".gitconfig").write_text(f'[url "{github.as_uri()}/"]\n\tinsteadOf = {GITHUB}\n')
    clone = computer.home / "musicctl"
    computer.run("git", "clone", "--quiet", f"{GITHUB}{REPOSITORY}", str(clone))
    git(clone, "reset", "--quiet", "--hard", commit)
    return clone


def try_clone(files: Path, version: str, folder: Path) -> None:
    """A broken file changes nothing; the right one brings the clone, the command and the GUI to `version`."""
    present = version_of(SOURCES)
    computer = Computer(folder / "home")
    computer.home.mkdir(parents=True)
    before = make_repository(folder / "github" / REPOSITORY, version)
    clone = make_clone(computer, folder / "github", before)
    computer.install(files, present, "--editable", str(clone))
    with releases(files, version, broken=True):
        refused = computer.tried("musicctl", "update", "--yes")
    print(refused.stdout, refused.stderr)
    if not refused.returncode or f"musicctl-gui-{version}" not in refused.stderr:
        raise RuntimeError("A broken file was taken, or nothing says that it is one")
    computer.has(present)
    if git(clone, "rev-parse", "HEAD") != before:
        raise RuntimeError("The clone is another one after a broken file")
    with releases(files, version):
        print(computer.run("musicctl", "update", "--yes"))
    computer.has(version)
    if git(clone, "rev-parse", "HEAD") != git(clone, "rev-parse", f"v{version}^{{commit}}"):
        raise RuntimeError("The clone is not at the release")
    if git(clone, "status", "--porcelain") or git(clone, "branch", "--show-current") != "main":
        raise RuntimeError("The clone is not a clean main any more")


if __name__ == "__main__":
    try_clone(Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve())
