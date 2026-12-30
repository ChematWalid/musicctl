"""
Drives: how much space there is, and what files on them can be, found out by trying.

What a folder takes depends on its file system more than on the operating system: a stick with FAT is the same
everywhere.
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Iterable
from pathlib import Path

from .files import remove, remove_tree
from .names import allowed

HARD_NAMES = ("a", "A", '<>:"|?*\\', "dot.", "con.mp3")
"""What only some file systems accept; the first two are one name on others."""
PROBE = ".probe"
SHORT_NAME = 140
"""Bytes that a name can have everywhere."""


def standing(path: Path) -> Path:
    """`path`, or the nearest folder above it that exists. Raises `FileNotFoundError` if its drive is missing."""
    for folder in (path, *path.parents):
        if folder.is_dir():
            return folder
    raise FileNotFoundError(f"There is no drive for {path}")


def free_space(path: Path) -> int:
    """Bytes that are free where `path` is or would be; 0 without its drive."""
    try:
        return shutil.disk_usage(standing(path)).free
    except FileNotFoundError:
        return 0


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
            remove_tree(probe)
        else:
            remove(probe)


def takes_hard_link(source: Path, folder: Path) -> bool:
    """Whether the existing `folder` can have a hard link to the file `source`."""
    probe = _probe(folder)
    try:
        os.link(source, probe)
    except OSError:
        return False
    remove(probe)
    return True


def takes_links(folder: Path) -> bool:
    """Whether files in the existing `folder` can have links in it, of either sort. FAT has none."""
    file, link = _probe(folder), _probe(folder)
    file.touch()
    try:
        if takes_hard_link(file, folder):
            return True
        try:
            os.symlink(file.name, link)
        except (OSError, NotImplementedError):
            return False
        remove(link)
        return True
    finally:
        remove(file)


def _refused(folder: Path, names: Iterable[str]) -> list[str]:
    """Windows takes some of the others too, and makes something else of them."""
    probe = _probe(folder)
    probe.mkdir()
    refused = []
    try:
        for name in names:
            try:
                if not allowed(name):
                    raise ValueError(name)
                (probe / name).touch(exist_ok=False)
            except (OSError, ValueError):
                refused.append(name)
    finally:
        remove_tree(probe)
    return refused


def refused_names(folder: Path, names: Iterable[str]) -> list[str]:
    """
    Those of `names` that no file in the existing `folder` can have, or that mean the same file there.

    One that takes the hard names takes everything that is not too long.
    """
    if not _refused(folder, HARD_NAMES):
        names = [name for name in names if len(name.encode(errors="replace")) > SHORT_NAME]
    return _refused(folder, names)
