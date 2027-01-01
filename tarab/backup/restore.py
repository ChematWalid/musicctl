"""Restoring a backup: worked out first, then written."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tomllib
import zipfile
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from ..core.config import MusicConfig, config_from_dict
from ..core.fsutil import atomic_write_bytes, atomic_write_text
from ..core.lock import library_lock
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..core.playlist_covers import FOLDER as PICTURES
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..core.toml import dump_toml
from ..errors import TarabError
from ..formats.m3u import M3U
from ..history.journal import FILENAMES as PLAYS
from ..platform.files import read_bytes, remove, replace
from ..platform.names import same_file
from ..platform.reading import read_if_there
from ..themes.store import folder as themes_folder
from ..themes.store import themes
from .archive import Contents, read_archive
from .config import merge_config, without_searches
from .create import create_backup
from .layout import (
    PINS,
    shown,
)
from .names import clean_playlists, clean_themes
from .state import merge_state, parse_local

log = logging.getLogger("tarab")


@dataclass
class RestoreReport:
    """
    What a restore changed.

    Attributes:
        themes_not_used: Those that this version cannot read, with the reason.
        config: "restored", "unchanged" or "none".
        queries_not_used: Of `spotify.queries`, those that are no links: see `without_searches`.
    """

    playlists: list[str]
    themes: list[str]
    themes_not_used: list[str]
    state: list[str]
    lyrics: int
    audio_added: int
    audio_kept: int
    missing_audio: int
    config: str
    paths_not_used: list[str]
    queries_not_used: list[str]
    playlists_dir: str
    safety_backup: str = ""


@dataclass
class Plan:
    """A checked restore: `cfg` is the configuration that applies afterwards."""

    contents: Contents
    cfg: MusicConfig
    new_config: str | None
    report: RestoreReport


def _config_after(
    cfg: MusicConfig, contents: Contents, with_paths: bool
) -> tuple[MusicConfig, str | None, list[str], list[str]]:
    """The config after the restore, its text if that changes, and the archived paths and queries not used."""
    if contents.config_text is None:
        return cfg, None, [], []
    archived = tomllib.loads(contents.config_text)
    text: str | None = None
    try:
        usable, queries = (archived, []) if with_paths else without_searches(archived, cfg.raw)
        merged, unused = merge_config(usable, cfg.raw, with_paths)
        if merged != cfg.raw:
            text = contents.config_text if merged == archived else dump_toml(merged)
        new_cfg = config_from_dict(merged)
        if text is not None and tomllib.loads(text) != merged:
            raise ValueError("its values cannot be written back")
    except (ValueError, TypeError, AttributeError) as exc:
        raise TarabError(f"The config in the backup is not valid: {exc}. Nothing was changed.") from exc
    return new_cfg, text, unused, queries


def plan_restore(cfg: MusicConfig, zf: zipfile.ZipFile, with_paths: bool = False) -> Plan:
    """
    Check the archive and work out what a restore would do, changing nothing.

    Raises:
        TarabError: If the archive or the resulting config is not usable, or the disk is too small.
    """
    contents = read_archive(zf)
    clean_themes(contents, [theme.name for theme in themes(cfg)])
    new_cfg, new_config, unused, queries = _config_after(cfg, contents, with_paths)
    clean_playlists(contents, PlaylistStore(new_cfg).names())
    tracks = new_cfg.tracks_dir
    audio = {n for n in contents.tracks if Path(n).suffix.lower() in AUDIO_EXTENSIONS}
    kept = {n for n in audio if os.path.lexists(tracks / n)}
    needed = sum(zf.getinfo(f"tracks/{n}").file_size for n in contents.tracks if n not in kept)
    existing_parent = next(p for p in (tracks, *tracks.parents) if p.is_dir())
    if needed > shutil.disk_usage(existing_parent).free:
        raise TarabError(
            f"Not enough free space in {existing_parent} ({needed / 1024**2:.0f} MiB needed).",
            action="full_disk",
        )
    wanted = {e.filename for entries in contents.playlists.values() for e in entries}
    report = RestoreReport(
        playlists=list(contents.playlists),
        themes=[Path(name).stem for name in contents.themes],
        themes_not_used=[
            shown(f"{Path(name).stem}: {why}") for name, why in contents.themes_not_used.items()
        ],
        state=list(contents.state),
        lyrics=len(contents.tracks) - len(audio),
        audio_added=len(audio - kept),
        audio_kept=len(kept),
        missing_audio=sum(n not in audio and not (tracks / n).is_file() for n in wanted),
        config="none" if contents.config_text is None else "restored" if new_config else "unchanged",
        paths_not_used=unused,
        queries_not_used=queries,
        playlists_dir=str(new_cfg.playlists_dir),
    )
    return Plan(contents, new_cfg, new_config, report)


def apply_restore(
    cfg: MusicConfig, zf: zipfile.ZipFile, plan: Plan, progress: StepProgress = no_progress
) -> RestoreReport:
    """
    Save the current state as a backup, then write the planned files (the caller holds the library and the themes).

    The playlists come before their pins: a snapshot has those of before, for `undo`.
    A config that is a symlink stays one.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = cfg.state_dir / "backups"
    safety = create_backup(cfg, folder / f"before-restore-{stamp}.zip")
    for problem in safety.problems:
        log.warning("Not in the safety backup: %s", problem)
    plan.report.safety_backup = safety.file
    log.info("Current state saved to %s", safety.file)

    new = plan.cfg
    other = new.state_dir != cfg.state_dir
    with library_lock(new.state_dir) if other else nullcontext():
        _write_tracks(new.tracks_dir, zf, plan.contents.tracks, progress)
        _set_aside_if_unreadable(new.state_dir / PINS, partial(parse_local, PINS))
        store = PlaylistStore(new)
        for name, entries in plan.contents.playlists.items():
            _set_aside_if_unreadable(store.index_path(name), M3U.loads)
            local = [
                PlaylistEntry(e.duration, e.label, store.entry_for_path(new.tracks_dir / e.filename))
                for e in entries
            ]
            store.save(name, local)
        for picture, data in plan.contents.pictures.items():
            atomic_write_bytes(new.state_dir / PICTURES / picture, data, 0o600, lasting=True)
        write_state(new.state_dir, plan.contents)
    _write_themes(cfg, plan.contents.themes)
    if plan.new_config is not None and cfg.path is not None:
        target = cfg.path.resolve()
        if target.is_file():
            atomic_write_bytes(folder / f"config-{stamp}.toml", read_bytes(target), 0o600, lasting=True)
        atomic_write_bytes(target, plan.new_config.encode(), 0o600, lasting=True)
    return plan.report


def _write_tracks(
    tracks_dir: Path, zf: zipfile.ZipFile, tracks: dict[str, float], progress: StepProgress
) -> None:
    """
    Add lyrics files and audio; audio that is already there stays as it is.

    The file time is kept, which is the "date added".
    """
    tracks_dir.mkdir(parents=True, exist_ok=True)
    tmp = tracks_dir / ".musicctl-restore.tmp"
    for done, (name, mtime) in enumerate(tracks.items(), start=1):
        target = tracks_dir / name
        if target.suffix.lower() in AUDIO_EXTENSIONS and os.path.lexists(target):
            continue
        remove(tmp, missing_ok=True)
        try:
            with zf.open(f"tracks/{name}") as src, tmp.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            os.utime(tmp, (mtime, mtime))
            replace(tmp, target)
        finally:
            remove(tmp, missing_ok=True)
        progress(done, len(tracks), name)


def _write_themes(cfg: MusicConfig, texts: dict[str, str]) -> None:
    """A theme that cannot be used is not in the safety backup, so it is set aside. A link stays one."""
    unusable = {same_file(theme.path.name): theme.problem for theme in themes(cfg) if theme.problem}
    for name, text in texts.items():
        target = (themes_folder(cfg) / name).resolve()
        if (problem := unusable.get(same_file(name))) and os.path.lexists(target):
            _set_aside(target, problem)
        atomic_write_text(target, text)


def _set_aside(path: Path, why: object) -> None:
    """Rename a file to `<name>.unreadable`, or with a number behind it where there is one already."""
    aside, number = path.with_name(f"{path.name}.unreadable"), 2
    while os.path.lexists(aside):
        aside, number = path.with_name(f"{path.name}.unreadable-{number}"), number + 1
    log.warning("%s was unreadable (%s); kept as %s", path, why, aside.name)
    replace(path, aside)


def _set_aside_if_unreadable(path: Path, parse: Any) -> Any:
    """Parsed contents of `path`; a damaged file is set aside (None then)."""
    try:
        text = read_if_there(path)
        return None if text is None else parse(text)
    except ValueError as exc:
        _set_aside(path, exc)
        return None


def _add_plays(path: Path, archived: dict[str, Any]) -> None:
    """At the end of the file: it is never written anew, since a play may be noted at this moment."""
    known = _set_aside_if_unreadable(path, partial(parse_local, path.name)) or {}
    if new := [line for line in archived if line not in known]:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write("".join(f"\n{line}" for line in new))


def write_state(state_dir: Path, contents: Contents) -> None:
    """Merge the state of a backup with that of this machine."""
    no_pins: dict[str, Any] = {PINS: {}}
    for name, archived in (no_pins | contents.state).items():
        path = state_dir / name
        if name in PLAYS:
            _add_plays(path, archived)
            continue
        if not archived and not path.is_file():
            continue
        local = _set_aside_if_unreadable(path, partial(parse_local, name))
        merged = archived if local is None else merge_state(name, local, archived, contents.playlists)
        atomic_write_text(path, json.dumps(merged, indent=2, ensure_ascii=False))
