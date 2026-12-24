"""
Adding songs from any folder, with those inside it.

They are named after their tags. What the library has already stays out, and lyrics files come along. When songs
are moved, the old files are deleted at the end, only those whose copy was compared: broken off, the same command
goes on.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from ...core.config import MusicConfig, expand_path
from ...core.copying import Stamp, copy, link, same_content, stamp, stands_for
from ...core.fsutil import ensure_link
from ...core.merged import merged_files
from ...core.naming import AUDIO_EXTENSIONS, file_part, normalize_key, sanitize_filename
from ...core.progress import StepProgress, no_progress
from ...download.local import TrackIndex
from ...errors import MusicctlError, UsageError
from ...platform.drives import same_drive
from ...platform.files import remove, settle_folder
from ...services import daily_runs
from ...smart.tags import read_tags
from .checking import enough_space, size_of
from .folders import is_set_up
from .meter import Meter

log = logging.getLogger("musicctl")

How = Literal["copy", "move", "link"]
LYRICS = ".lrc"


@dataclass
class Added:
    """What came of it.

    Attributes:
        found: Songs in the folder.
        size: Their bytes.
        added: Songs that are new in the library.
        doubles: Files of songs that it has already.
        failed: Files that could not be read or written, with the reason.
        lyrics: Lyrics files that came along.
    """

    found: int = 0
    size: int = 0
    added: int = 0
    lyrics: int = 0
    doubles: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def songs_in(folder: Path, without: Collection[Path] = ()) -> Iterator[Path]:
    """The songs in `folder` and those inside it, but not in the folders `without` and hidden ones."""
    for root, folders, names in os.walk(folder):
        here = Path(root)
        folders[:] = sorted(name for name in folders if name[0] != "." and here / name not in without)
        songs = (n for n in sorted(names) if n[0] != "." and Path(n).suffix.lower() in AUDIO_EXTENSIONS)
        yield from (path for name in songs if (path := here / name).is_file())


class _Sources:
    """The files that were moved. They go together, once the names of their copies are on the drive."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._proofs: list[tuple[Path, Path, Stamp]] = []

    def add(self, source: Path, target: Path, proof: Stamp) -> None:
        """`source`, as `proof` identifies it, was compared with `target`."""
        self._proofs.append((source, target, proof))

    def delete(self) -> Iterator[str]:
        """
        Delete those that did not change since; yields why one could not be.

        The folder is written to its drive first, else a power cut could leave the song without a name at both
        places.
        """
        if self._proofs:
            settle_folder(self._folder)
        for source, target, proof in self._proofs:
            try:
                if stamp(source) == proof and stands_for(target, proof[0]):
                    remove(source)
            except OSError as exc:
                yield f"{source}: it was added, but cannot be deleted there: {exc}"


class _Library:
    """The names in `Tracks/`, with those that were just added; `known` are files that were to be added again."""

    def __init__(self, cfg: MusicConfig) -> None:
        self.folder = cfg.tracks_dir
        self.sources = _Sources(cfg.tracks_dir)
        names = os.listdir(self.folder) if self.folder.is_dir() else []
        self._index = TrackIndex(names, merged_files(cfg))
        self._taken = {name.casefold(): self.folder / name for name in names}
        self._new: dict[str, Path] = {}
        self.known: set[str] = set()

    def place(self, song: Path) -> tuple[Path, Path | None]:
        """
        Where `song` would go, and the file that is the same song (None: there is none).

        "Track 1" of several albums each get a number.
        """
        tags = read_tags(song)
        stem, key = sanitize_filename(song.stem), ""
        if tags.artist and tags.title:
            stem = f"{file_part(tags.artist)} - {file_part(tags.title)}"
            key = normalize_key(stem)
            found = self._index.find(tags.artist, tags.title)
            twin = self.folder / found if found else self._new.get(key)
            if twin:
                return twin, twin
        target, number = self.folder / f"{stem}{song.suffix.lower()}", 2
        while there := self._taken.get(target.name.casefold()):
            if there.is_file() and same_content(song, there):
                return there, there
            target, number = self.folder / f"{stem} ({number}){song.suffix.lower()}", number + 1
        return target, None

    def note(self, song: Path, target: Path) -> None:
        """`target` is there now, or would be."""
        self._taken[target.name.casefold()] = song if not target.exists() else target
        self._new[normalize_key(target.stem)] = target


def _bring(source: Path, target: Path, how: How, meter: Meter, sources: _Sources) -> None:
    """
    Put one file into the library; the source stays. Raises `OSError` or `MusicctlError`.

    Another drive, or one without links, needs a copy.
    """
    if how == "link":
        ensure_link(source, target, "hardlink")
        return
    if how == "copy" or source.is_symlink():
        proof = copy(source, target, meter.tick)
    else:
        try:
            proof = link(source, target)
        except FileExistsError:
            raise
        except OSError:
            proof = copy(source, target, meter.tick)
    if how == "move":
        sources.add(source, target, proof)


def _bring_lyrics(song: Path, target: Path, how: How, meter: Meter, sources: _Sources) -> int:
    lyrics, place = song.with_suffix(LYRICS), target.with_suffix(LYRICS)
    if not lyrics.is_file() or place.exists():
        return 0
    _bring(lyrics, place, how, meter, sources)
    return 1


def _drop_double(song: Path, twin: Path, sources: _Sources) -> None:
    """
    A song that was to be moved is there already, perhaps from a run that broke off.

    A file that the library itself uses stays.
    """
    mark = stamp(song)
    if song.is_symlink() or not same_content(song, twin) or stamp(song) != mark:
        return
    if song.samefile(twin) and (twin.is_symlink() or song.parent.samefile(twin.parent)):
        return
    sources.add(song, twin, mark)


def _ready(cfg: MusicConfig, raw: str | Path) -> Path:
    folder = expand_path(raw)
    if not folder.is_dir():
        raise UsageError(f"There is no folder {folder}.")
    if folder == cfg.tracks_dir or cfg.tracks_dir in folder.parents:
        raise UsageError(f"The songs in {folder} are in the library already.")
    if not cfg.tracks_dir.is_dir() and is_set_up(cfg):
        raise MusicctlError(f"The folder of the songs is not there: {cfg.tracks_dir}. Is its disk connected?")
    return folder


def add(
    cfg: MusicConfig,
    raw: str | Path,
    how: How = "copy",
    dry_run: bool = False,
    progress: StepProgress = no_progress,
) -> Added:
    """
    Add the songs of the folder `raw` to the library.

    Args:
        how: `copy` changes nothing there; `move` deletes what was copied and compared; `link` lets the library
            use the files where they are.

    Raises:
        UsageError: If there is no such folder, or it is in the library.
        MusicctlError: If there is too little space.
    """
    folder = _ready(cfg, raw)
    songs = list(songs_in(folder, (cfg.tracks_dir, cfg.playlists_dir, cfg.state_dir)))
    report = Added(found=len(songs), size=size_of(songs))
    if not dry_run:
        cfg.tracks_dir.mkdir(parents=True, exist_ok=True)
        if how == "copy" or (how == "move" and not same_drive(folder, cfg.tracks_dir)):
            enough_space(songs, cfg.tracks_dir)
    library, meter = _Library(cfg), Meter(songs, progress, reads_back=how != "link")
    for song in songs:
        meter.begin(song)
        try:
            _add_one(song, library, how, dry_run, report, meter)
        except (OSError, MusicctlError) as exc:
            log.warning("%s was not added: %s", song, exc)
            report.failed.append(f"{song}: {exc}")
        meter.end(song)
    if not dry_run:
        daily_runs.chosen_by_user(cfg.state_dir, library.known)
    for problem in library.sources.delete():
        log.warning("%s", problem)
        report.failed.append(problem)
    return report


def _add_one(song: Path, library: _Library, how: How, dry_run: bool, report: Added, meter: Meter) -> None:
    target, twin = library.place(song)
    if twin is not None:
        library.known.add(twin.name)
        report.doubles.append(str(song))
        if how == "move" and not dry_run:
            report.lyrics += _bring_lyrics(song, twin, how, meter, library.sources)
            _drop_double(song, twin, library.sources)
        return
    if not dry_run:
        _bring(song, target, how, meter, library.sources)
        report.lyrics += _bring_lyrics(song, target, how, meter, library.sources)
    library.note(song, target)
    report.added += 1
