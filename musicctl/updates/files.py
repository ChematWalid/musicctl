"""The files of a release: getting them, and checking that they are what was released."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection
from pathlib import Path

from .. import __version__
from ..core.progress import StepProgress
from ..errors import MusicctlError
from ..platform.files import read_bytes, remove, remove_tree, replace
from . import memory, source
from .release import File, Release
from .versions import is_version

SUMS = "SHA256SUMS"
MOST_SUMS = 64 * 1024
LINE = re.compile(r"([0-9a-f]{64}) [ *]([^/\\]+)")


def place(state_dir: Path, version: str) -> Path:
    """The folder with the files of `version`."""
    return memory.folder(state_dir) / version


def _is_checked(path: Path, file: File) -> bool:
    return path.is_file() and hashlib.sha256(read_bytes(path)).hexdigest() == file.sha256


def are_here(state_dir: Path, release: Release, names: Collection[str]) -> bool:
    """Whether all are there in full. They got their names after they were checked, and are checked again when used."""
    paths = {name: place(state_dir, release.version) / name for name in names}
    return all(
        name in release.files and path.is_file() and path.stat().st_size == release.files[name].size
        for name, path in paths.items()
    )


def _sums(version: str) -> dict[str, str]:
    """The checksums that the release itself has, by the names of its files."""
    text = source.read(source.file_address(version, SUMS), MOST_SUMS).decode("ascii", "replace")
    return {found[2]: found[1] for line in text.splitlines() if (found := LINE.fullmatch(line))}


def get(state_dir: Path, release: Release, names: Collection[str], progress: StepProgress) -> Path:
    """
    Have the files `names` of `release` in the folder that is returned. What is there and right is not fetched again.

    Raises:
        NotReachedError: If they do not arrive.
        MusicctlError: If one is not what was released.
    """
    folder = place(state_dir, release.version)
    forget_others(state_dir, release.version, __version__)
    missing = [name for name in names if not _is_checked(folder / name, release.files[name])]
    if not missing:
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    sums, total, before = _sums(release.version), sum(release.files[name].size for name in missing), 0
    for name in missing:
        file, part = release.files[name], folder / f"{name}.part"

        def among_all(done: int, _size: int, _name: str, name: str = name, before: int = before) -> None:
            progress(before + done, total, name)

        try:
            source.save(source.file_address(release.version, name), part, file.size, among_all)
            if sums.get(name) != file.sha256 or not _is_checked(part, file):
                raise MusicctlError(
                    f"{name} is damaged, or not the file that was released. Nothing was installed."
                )
            replace(part, folder / name)
        finally:
            remove(part, missing_ok=True)
        before += file.size
    return folder


def forget_others(state_dir: Path, *versions: str) -> None:
    """Delete the files of all versions but these."""
    root = memory.folder(state_dir)
    for old in root.iterdir() if root.is_dir() else ():
        if is_version(old.name) and old.name not in versions:
            remove_tree(old, ignore_errors=True)
