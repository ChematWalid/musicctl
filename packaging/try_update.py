"""Updates a real Tarab of a made-up user from one version to the next, and this one is installed from a clone.

Usage: python try_update.py FILES VERSION FOLDER [BEFORE]

FILES has the wheel and the archive of the GUI of the present version and of VERSION, which is newer. FOLDER is made: the
user lives in it, and the repository that stands in for GitHub is there too. The releases are those of `releases.py`.
With BEFORE, a release that was called musicctl, FILES has its files too, and it updates itself from these to VERSION.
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

from releases import ARCHIVES, HERE, REPOSITORY, WHEELS, Release, server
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
    def programs(self) -> Path:
        return self.home / ".local/bin"

    @property
    def gui(self) -> Path:
        return self.one_of(self.programs, "tarab-gui", "musicctl-gui")

    @staticmethod
    def one_of(folder: Path, *names: str) -> Path:
        """The first that is in `folder`."""
        return next(folder / name for name in names if (folder / name).is_file())

    @property
    def environment(self) -> dict[str, str]:
        """The variables of the user. What uv downloaded for others is not downloaded again."""
        known = {
            name: value for name, value in os.environ.items() if not name.startswith(("XDG_", "UV_TOOL_"))
        }
        own = {
            "HOME": str(self.home),
            "PATH": f"{self.programs}{os.pathsep}{os.environ['PATH']}",
            **dict.fromkeys(("TARAB_RELEASES", "MUSICCTL_RELEASES"), f"http://{HERE}:{PORT}"),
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
        wheel, archive = (
            self.one_of(files, *(name.format(version) for name in kind)) for kind in (WHEELS, ARCHIVES)
        )
        self.run("uv", "tool", "install", *(package or (str(wheel),)))
        with tarfile.open(archive) as packed:
            packed.extractall(self.home / "unpacked", filter="data")
        self.run(str(self.home / "unpacked" / archive.name.removesuffix(".tar.gz") / "install.sh"))
        self.has(version)

    def has(self, version: str) -> None:
        """Raises `RuntimeError` if the command or the GUI is of another version."""
        command = self.one_of(self.programs, "tarab", "musicctl")
        found = [self.run(str(program), "--version").split()[-1] for program in (command, self.gui)]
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
    clone = computer.home / "tarab"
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
        refused = computer.tried("tarab", "update", "--yes")
    print(refused.stdout, refused.stderr)
    if not refused.returncode or f"tarab-gui-{version}" not in refused.stderr:
        raise RuntimeError("A broken file was taken, or nothing says that it is one")
    computer.has(present)
    if git(clone, "rev-parse", "HEAD") != before:
        raise RuntimeError("The clone is another one after a broken file")
    with releases(files, version):
        print(computer.run("tarab", "update", "--yes"))
    computer.has(version)
    if git(clone, "rev-parse", "HEAD") != git(clone, "rev-parse", f"v{version}^{{commit}}"):
        raise RuntimeError("The clone is not at the release")
    if git(clone, "status", "--porcelain") or git(clone, "branch", "--show-current") != "main":
        raise RuntimeError("The clone is not a clean main any more")


def try_former(files: Path, version: str, folder: Path, before: str) -> None:
    """All that the user has under the name musicctl stays, and both names start `version`."""
    computer = Computer(folder)
    settings = folder / ".config/musicctl/config.toml"
    settings.parent.mkdir(parents=True)
    settings.write_text('[gui]\ntheme = "musicctl"\n', encoding="utf-8")
    computer.install(files, before)
    computer.run("musicctl", "playlist", "create", "Evening")
    kept = {path: path.read_bytes() for path in (settings, *(folder / "Music").rglob("*.m3u8"))}
    with releases(files, version):
        print(computer.run("musicctl", "update", "--yes"))
    computer.has(version)
    said = [computer.run(name, "--version").strip() for name in ("musicctl", "musicctl-gui")]
    if said != [f"musicctl {version}", f"musicctl-gui {version}"]:
        raise RuntimeError(f"The former names say {said}")
    if len(kept) < 2 or kept != {path: path.read_bytes() for path in kept}:
        raise RuntimeError("The settings or the playlists are not the same")
    if "Evening" not in computer.run("tarab", "list", "--names") or str(settings) not in computer.run(
        "tarab", "config"
    ):
        raise RuntimeError("Tarab does not know what musicctl had")


if __name__ == "__main__":
    places = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve()
    if sys.argv[4:]:
        try_former(*places, sys.argv[4])
    else:
        try_clone(*places)
