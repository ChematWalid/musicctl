"""
What differs between computers and file systems, for the library and the setup: folders, links, programs.

Everything here that asks which system it is belongs into `platform/` once that exists.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import uuid
from collections.abc import Iterable
from pathlib import Path

INSTALLERS = {
    "winget": "winget install --id {}",
    "pacman": "sudo pacman -S {}",
    "apt": "sudo apt install {}",
    "dnf": "sudo dnf install {}",
    "zypper": "sudo zypper install {}",
    "brew": "brew install {}",
    "uv": "uv tool install {}",
    "pipx": "pipx install {}",
}
"""How each package manager installs something; those of the system come first."""

HARD_NAMES = ("a", "A", '<>:"|?*\\', "dot.", "con.mp3")
"""What only some file systems accept; the first two are one name on others."""
PROBE = ".probe"
SHORT_NAME = 140
"""Bytes that a name can have everywhere."""


def music_folder() -> Path:
    """Where this user keeps music."""
    if sys.platform.startswith("linux"):
        folder = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "user-dirs.dirs"
        text = folder.read_text(encoding="utf-8", errors="replace") if folder.is_file() else ""
        if found := re.search(r'^XDG_MUSIC_DIR="(?:\$HOME/)?([^"]+)"', text, re.M):
            return Path.home() / found[1]
    return Path.home() / "Music"


def install_command(packages: dict[str, str]) -> str:
    """How to install a program here: `packages` has its name for each of `INSTALLERS` ("" if none is found)."""
    for installer, command in INSTALLERS.items():
        if installer in packages and shutil.which(installer):
            return command.format(packages[installer])
    return ""


def standing(path: Path) -> Path:
    """`path`, or the nearest folder above it that exists."""
    return next(folder for folder in (path, *path.parents) if folder.is_dir())


def free_space(path: Path) -> int:
    """Bytes that are free where `path` is or would be."""
    return shutil.disk_usage(standing(path)).free


def same_drive(one: Path, other: Path) -> bool:
    """Whether both are, or would be, on one file system."""
    return standing(one).stat().st_dev == standing(other).stat().st_dev


def _probe(folder: Path) -> Path:
    """The name of something that is only made to see whether it can be."""
    return folder / f".musicctl-{uuid.uuid4().hex}{PROBE}"


def remove_probes(folder: Path) -> None:
    """Delete what a check that was killed left behind in `folder`."""
    for probe in folder.glob(f".musicctl-*{PROBE}"):
        if probe.is_dir():
            shutil.rmtree(probe)
        else:
            probe.unlink()


def can_link(source: Path, folder: Path) -> bool:
    """Whether the existing `folder` can have hard links to the file `source`."""
    probe = _probe(folder)
    try:
        os.link(source, probe)
    except OSError:
        return False
    probe.unlink()
    return True


def can_have_links(folder: Path) -> tuple[bool, bool]:
    """Whether files in the existing `folder` can have hard links, and symbolic ones, in it. FAT has neither."""
    file = _probe(folder)
    link = _probe(folder)
    file.touch()
    try:
        hard = can_link(file, folder)
        try:
            os.symlink(file.name, link)
        except (OSError, NotImplementedError):
            return hard, False
        link.unlink()
        return hard, True
    finally:
        file.unlink()


def _refused(folder: Path, names: Iterable[str]) -> list[str]:
    probe = _probe(folder)
    probe.mkdir()
    refused = []
    try:
        for name in names:
            try:
                (probe / name).touch(exist_ok=False)
            except (OSError, ValueError):
                refused.append(name)
    finally:
        shutil.rmtree(probe)
    return refused


def refused_names(folder: Path, names: Iterable[str]) -> list[str]:
    """Those of `names` that no file in the existing `folder` can have, or that mean the same file there."""
    if not _refused(folder, HARD_NAMES):  # it takes everything that is not too long
        names = [name for name in names if len(name.encode(errors="replace")) > SHORT_NAME]
    return _refused(folder, names)


def settle(descriptor: int) -> None:
    """Write an open file to its drive, and forget it, so that reading it asks the drive."""
    os.fsync(descriptor)
    if hasattr(os, "posix_fadvise"):
        os.posix_fadvise(descriptor, 0, 0, os.POSIX_FADV_DONTNEED)


def settle_all() -> None:
    """Write everything to the drives, also the names of new files."""
    if hasattr(os, "sync"):
        os.sync()
