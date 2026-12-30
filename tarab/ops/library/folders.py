"""Where the library is, what is wrong with that, and using another one."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ...core.config import MusicConfig, expand_path, resolve_config_path
from ...core.naming import AUDIO_EXTENSIONS
from ...core.snapshots import Snapshots
from ...core.toml import set_key
from ...errors import MusicctlError, UnusableFileError, UsageError
from ...platform.drives import free_space
from ...platform.files import can_change
from ..config_file import rewrite
from .identity import is_empty_place, remember
from .plan import load

TRACKS, PLAYLISTS = "Tracks", "Playlists"
"""The two folders in the folder of a library."""
SONG_FILES = AUDIO_EXTENSIONS | {".lrc"}
INDEX = ".m3u8"


@dataclass(frozen=True)
class FolderState:
    """One of the two folders.

    Attributes:
        items: How many songs or playlists are in it.
        size: Bytes that it takes; what playlists link to counts for the songs.
        free: Bytes that are free on its drive.
        problem: What is wrong with it, for people ("" when nothing is).
    """

    path: str
    exists: bool
    items: int
    size: int
    free: int
    problem: str


def files_in(folder: Path, suffixes: frozenset[str]) -> list[Path]:
    """The files directly in `folder` with one of `suffixes`, sorted, without hidden ones and dead links."""
    if not folder.is_dir():
        return []
    with os.scandir(folder) as entries:
        names = [
            entry.name
            for entry in entries
            if os.path.splitext(entry.name)[1].lower() in suffixes
            and not entry.name.startswith(".")
            and entry.is_file()
        ]
    return [folder / name for name in sorted(names)]


def _stats(folder: Path) -> Iterator[os.stat_result]:
    """Of every file in `folder` and the folders inside it."""
    for root, _, names in os.walk(folder):
        for name in names:
            yield os.lstat(os.path.join(root, name))


def is_set_up(cfg: MusicConfig) -> bool:
    """Whether the user has chosen a folder: if it is missing then, its disk is, and it is not to be made anew."""
    return bool(cfg.section("paths").get("tracks_dir"))


def _is_chosen(cfg: MusicConfig, what: str) -> bool:
    """That of the playlists can also be chosen alone."""
    return is_set_up(cfg) or (what == "playlists" and bool(cfg.section("paths").get("playlists_dir")))


def _problem(cfg: MusicConfig, path: Path, what: str) -> str:
    """Why a folder cannot be used; one that is not there yet is made with the first song."""
    if not path.is_dir() and not _is_chosen(cfg, what):
        return ""
    if not path.is_dir():
        return (
            f"The folder of the {what} is not there: {path}. Connect its disk first. "
            "If it is to be a new folder, make it."
        )
    if is_empty_place(cfg, path):
        return (
            f"The folder of the {what} is empty, and not the one that had {what} before: {path}. "
            "Connect its disk first. Only to begin anew, use the empty folder."
        )
    if not can_change(path):
        return f"The folder of the {what} cannot be changed: {path}."
    return ""


def refuse_missing(cfg: MusicConfig, needs_playlists: bool = False) -> None:
    """
    Raises `MusicctlError` when a folder of the library is not there and is not to be made anew, or when only the
    empty place of its disk is there.

    That of the playlists may be missing until the first one is made, unless `needs_playlists`.
    """
    for path, what in ((cfg.tracks_dir, "songs"), (cfg.playlists_dir, "playlists")):
        if path.is_dir():
            if is_empty_place(cfg, path):
                raise MusicctlError(_problem(cfg, path, what), action="keep_library")
            continue
        if not (problem := _problem(cfg, path, what)):
            continue
        if what == "songs" or needs_playlists or Snapshots(cfg.state_dir).latest_changed() is not None:
            raise MusicctlError(problem, action="connect_disk")


def keep(cfg: MusicConfig, dry_run: bool = False) -> None:
    """Go on with the folders as they are, also empty ones. Raises `MusicctlError` when one is not there."""
    for path, what in ((cfg.tracks_dir, "songs"), (cfg.playlists_dir, "playlists")):
        if not path.is_dir() and (problem := _problem(cfg, path, what)):
            raise MusicctlError(problem, action="connect_disk")
    if not dry_run:
        remember(cfg, also_empty=True)


def begins_anew(cfg: MusicConfig) -> bool:
    """Whether to go on with the folders as they are means to begin with an empty one."""
    return any(path.is_dir() and is_empty_place(cfg, path) for path in (cfg.tracks_dir, cfg.playlists_dir))


def look(cfg: MusicConfig) -> tuple[FolderState, FolderState]:
    """The folder of the songs, and that of the playlists."""
    songs, playlists = cfg.tracks_dir, cfg.playlists_dir
    counted = {(st.st_dev, st.st_ino): st.st_size for st in _stats(songs)}
    linked = {(st.st_dev, st.st_ino): st.st_size for st in _stats(playlists)}
    return (
        FolderState(
            str(songs),
            songs.is_dir(),
            len(files_in(songs, AUDIO_EXTENSIONS)),
            sum(counted.values()),
            free_space(songs),
            _problem(cfg, songs, "songs"),
        ),
        FolderState(
            str(playlists),
            playlists.is_dir(),
            len(files_in(playlists, frozenset({INDEX}))),
            sum(size for file, size in linked.items() if file not in counted),
            free_space(playlists),
            _problem(cfg, playlists, "playlists"),
        ),
    )


def refuse_inside(cfg: MusicConfig, folder: Path) -> None:
    """Raises `UsageError` for a folder in one that musicctl fills itself."""
    for own, what in ((cfg.tracks_dir, "songs"), (cfg.playlists_dir, "playlists"), (cfg.state_dir, "state")):
        if folder == own or own in folder.parents:
            raise UsageError(f"{folder} is in the folder of the {what} ({own}): choose one outside of it.")


def point_to(
    cfg: MusicConfig, tracks: Path, playlists: Path, link_mode: str = "", dry_run: bool = False
) -> MusicConfig:
    """Write both folders into the config file, at once, and `sync.link_mode` if one is given."""

    def change(text: str) -> str:
        text = set_key(text, ("paths", "tracks_dir"), str(tracks))
        text = set_key(text, ("paths", "playlists_dir"), str(playlists))
        return set_key(text, ("sync", "link_mode"), link_mode) if link_mode else text

    return rewrite(cfg, cfg.path or resolve_config_path(), change, dry_run)


def use(cfg: MusicConfig, raw: str | Path, create: bool = False, dry_run: bool = False) -> MusicConfig:
    """
    Make another folder the library: one that is a library already, or an empty one.

    Args:
        create: It may be missing: then it is made.

    Raises:
        UsageError: If it is neither, or in a folder of musicctl, or a move has not ended.
        MusicctlError: If it cannot be written, or is the library in use and its disk is missing.
    """
    folder = expand_path(raw)
    if load(cfg.state_dir):
        raise UsageError("A move of the library has not ended.", action="show_library")
    if folder / TRACKS == cfg.tracks_dir and is_set_up(cfg) and not cfg.tracks_dir.is_dir():
        raise MusicctlError(_problem(cfg, cfg.tracks_dir, "songs"), action="connect_disk")
    refuse_inside(cfg, folder)
    if folder.exists() and not folder.is_dir():
        raise UsageError(f"{folder} is not a folder.")
    if not folder.exists() and not create:
        raise UsageError(f"There is no folder {folder}.")
    tracks, playlists = folder / TRACKS, folder / PLAYLISTS
    if folder.is_dir() and not tracks.is_dir() and any(folder.iterdir()):
        raise UsageError(
            f"{folder} is no library: it has other files, but no folder “{TRACKS}”. "
            "Songs can be added from there instead.",
            action="add_songs",
        )
    if not dry_run:
        try:
            for path in (tracks, playlists):
                path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise UnusableFileError(f"Cannot write in {folder}: {exc.strerror}.", folder) from exc
        if not can_change(tracks) or not can_change(playlists):
            raise UnusableFileError(f"Cannot write in {folder}.", folder)
    return point_to(cfg, tracks, playlists, dry_run=dry_run)
