"""What has to be right before a move begins. Nothing is changed when it is not."""

from __future__ import annotations

from pathlib import Path

from ...core.config import MusicConfig
from ...core.fsutil import LINK_MODES, remove_empty
from ...errors import MusicctlError, UnusableFileError, UsageError
from ...platform.drives import (
    free_space,
    refused_names,
    same_drive,
    standing,
    takes_hard_link,
    takes_links,
)
from ...platform.files import can_change
from .folders import INDEX, PLAYLISTS, SONG_FILES, TRACKS, files_in, refuse_inside
from .plan import Plan

SPARE_BYTES = 100 * 1024**2
"""What has to stay free on the new drive."""
NO_LINKS = "m3u"
"""`sync.link_mode` for drives where files cannot have two names."""
SHOWN_NAMES = 5


def size_of(files: list[Path]) -> int:
    """Bytes of `files`; one with two names counts once."""
    stats = [file.stat() for file in files if not file.is_symlink()]
    return sum({(st.st_dev, st.st_ino): st.st_size for st in stats}.values())


def _is_used(folder: Path) -> bool:
    """Whether anything but what an earlier try left behind is in `folder`."""
    return any(not path.name.startswith(".musicctl-") for path in folder.iterdir())


def _writable(folder: Path) -> None:
    if not can_change(folder):
        raise UnusableFileError(f"Cannot write in {folder}: you have no right to.", folder)


def check(cfg: MusicConfig, folder: Path) -> Plan:
    """
    The plan to move the library to `folder`, as far as it can be told without writing there.

    Raises:
        UsageError: If that is no place for it.
        MusicctlError: If something is missing: a folder, rights or space.
    """
    old, old_playlists = cfg.tracks_dir, cfg.playlists_dir
    if not any(above.is_dir() for above in folder.parents):
        raise UsageError(f"There is no drive for {folder}.")
    if not old.is_dir():
        raise MusicctlError(
            f"The folder of the songs is not there: {old}. Connect its disk first.", action="connect_disk"
        )
    tracks, playlists = folder / TRACKS, folder / PLAYLISTS
    if tracks == old and playlists == old_playlists:
        raise UsageError(f"The library is in {folder} already.")
    refuse_inside(cfg, folder)
    for new in (tracks, playlists):
        if new.exists() and (not new.is_dir() or _is_used(new)):
            raise UsageError(f"{new} is there already and not empty: choose a folder that has neither.")
        if new in old.parents or new in old_playlists.parents:
            raise UsageError(f"The library is in {new} itself: choose another folder.")
    for present in (old, old_playlists, standing(folder)):
        if present.is_dir():
            _writable(present)
    linked = same_drive(folder, old)
    if not linked:
        enough_space(files_in(old, SONG_FILES), folder)
    return Plan(old, old_playlists, tracks, playlists, linked)


def enough_space(files: list[Path], folder: Path) -> None:
    """Raises `MusicctlError` if `folder` has no room for `files`."""
    needed, free = size_of(files) + SPARE_BYTES, free_space(folder)
    if needed > free:
        raise MusicctlError(
            f"There is too little space in {folder}: {needed / 1024**3:.1f} GB are needed, "
            f"{free / 1024**3:.1f} GB are free.",
            action="full_disk",
        )


def prepare(cfg: MusicConfig, plan: Plan) -> Plan:
    """
    Make the new folders and try there what `check` could only guess: links, and the names of the files.

    Raises:
        MusicctlError: If the songs cannot be there as they are.
    """
    for new in (plan.tracks, plan.playlists):
        new.mkdir(parents=True, exist_ok=True)
    songs = files_in(plan.old_tracks, SONG_FILES)
    lists = files_in(plan.old_playlists, frozenset({INDEX}))
    refused = refused_names(plan.tracks, [file.name for file in songs])
    refused += refused_names(plan.playlists, [file.name for file in lists])
    if refused:
        for new in (plan.tracks, plan.playlists):
            remove_empty(new)
        more = f" and {len(refused) - SHOWN_NAMES} more" if len(refused) > SHOWN_NAMES else ""
        raise MusicctlError(
            f"The drive of {plan.tracks} does not take these names, or takes two of them for one: "
            f"{', '.join(refused[:SHOWN_NAMES])}{more}. Rename them first."
        )
    plain = next((file for file in songs if not file.is_symlink()), None)
    linked = plain is not None and takes_hard_link(plain, plan.tracks)
    if not linked:
        enough_space(songs, plan.tracks)
    possible = cfg.link_mode not in LINK_MODES or takes_links(plan.playlists)
    return Plan(
        plan.old_tracks,
        plan.old_playlists,
        plan.tracks,
        plan.playlists,
        linked,
        "" if possible else NO_LINKS,
    )
