"""
Deleting the old files of a library that was moved: the only place where a move deletes something.

A file goes only if its copy was compared, it has not changed since, and the copy is there. What was not
copied stays.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from ...core.copying import Stamp, stamp
from ...core.fsutil import remove_empty
from ...errors import FileInUseError, MusicctlError
from ...platform.files import remove
from ...ui.plural import count
from .folders import INDEX
from .plan import Journal, Plan, Proof

log = logging.getLogger("musicctl")


def _is_one_file(old: Path, new: Path) -> bool:
    """Whether both are names of one file: then the other name stays."""
    return stamp(old)[2:] == stamp(new)[2:]


def _is_proven(old: Path, proof: Proof) -> bool:
    if not (os.path.lexists(old) and os.path.lexists(proof.new)):
        return False
    return stamp(old) == proof.stamp or _is_one_file(old, proof.new)


def _links(folder: Path, plan: Plan, journal: Journal) -> list[Path]:
    """What in the folder of a playlist only leads to songs that were moved."""
    songs = {old: proof for old, proof in journal.items() if old.parent == plan.old_tracks}
    there = [proof for proof in songs.values() if os.path.lexists(proof.new)]
    stamps: set[Stamp] = {proof.stamp for proof in there}
    files = {stamp(proof.new)[2:] for proof in there}
    found = []
    for file in folder.iterdir():
        if file.is_symlink():
            proof = songs.get(Path(os.path.normpath(folder / os.readlink(file))))
            leads_to_moved = proof is not None and os.path.lexists(proof.new)
        else:
            mark = stamp(file)
            leads_to_moved = file.is_file() and (mark in stamps or mark[2:] in files)
        if leads_to_moved:
            found.append(file)
    return found


def clear(plan: Plan, journal: Journal) -> list[str]:
    """Delete the old files that are proven, and the folders that are empty then; returns what is left.

    Raises:
        FileInUseError: If some cannot be deleted now. All others are gone then.
        MusicctlError: If the new place is not there.
    """
    for old, new in ((plan.old_tracks, plan.tracks), (plan.old_playlists, plan.playlists)):
        if old.is_dir() and (not new.is_dir() or old.samefile(new)):
            raise MusicctlError(f"{new} is not where the library was moved to: nothing was deleted.")
    proofs = list(journal.items())
    lists = [old for old, _ in proofs if old.parent == plan.old_playlists and old.suffix == INDEX]
    folders = [folder for old in lists if (folder := old.with_suffix("")).is_dir()]
    links = [file for folder in folders for file in _links(folder, plan, journal)]
    # The links first, while the songs are there: afterwards a new file could look like one of them.
    busy = [file for file in links if not _delete(file)]
    busy += [old for old, proof in proofs if _is_proven(old, proof) and not _delete(old)]
    for folder in (*folders, plan.old_tracks, plan.old_playlists):
        remove_empty(folder)
    if busy:  # the proofs are still needed for them
        raise FileInUseError(
            f"{count(len(busy), 'old file')} cannot be deleted, such as {busy[0]}: another program has it open, "
            f"or you have no right to"
        )
    return left_in(plan)


def _delete(file: Path) -> bool:
    """Whether it worked; if not, another program has the file open."""
    try:
        remove(file)
    except PermissionError as exc:
        log.debug("%s stays for now: %s", file, exc)
        return False
    return True


def left_in(plan: Plan) -> list[str]:
    """What is still in the old folders, each folder as one."""
    folders = [folder for folder in (plan.old_tracks, plan.old_playlists) if folder.is_dir()]
    return sorted(str(path) for folder in folders for path in folder.iterdir())
