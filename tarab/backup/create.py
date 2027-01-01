"""Writing a backup."""

from __future__ import annotations

import json
import logging
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .. import __version__
from ..core.config import MARK, MusicConfig
from ..core.damaged import DamagedFileError
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS, sanitize_filename
from ..core.playlist_covers import PlaylistCovers
from ..core.progress import StepProgress, no_progress
from ..core.rewriting import to_drive
from ..core.secrets import SECRETS_PATH
from ..errors import UnreadableError, UsageError
from ..formats.m3u import M3U
from ..history.lastfm import session_path
from ..platform.files import remove, replace
from ..platform.reading import read_text
from ..services.ytmusic import auth_file
from ..themes.file import read as read_theme
from ..themes.file import text_of
from ..themes.store import themes
from ..ui.plural import count
from .config import scrub_config
from .layout import (
    CONFIG,
    FORMAT,
    MANIFEST,
    PICTURES,
    THEMES,
    TRACK_SUFFIXES,
    is_state,
    name_problem,
    private,
)
from .state import parse_state

log = logging.getLogger("tarab")


@dataclass
class BackupReport:
    """What a backup contains and what it leaves out."""

    file: str
    playlists: int = 0
    lyrics: int = 0
    audio: int = 0
    state: list[str] = field(default_factory=list)
    config: bool = False
    themes: int = 0
    secrets_left_out: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _config(cfg: MusicConfig, report: BackupReport) -> dict[str, str]:
    if cfg.path is None or not cfg.path.is_file():
        return {}
    try:
        text, keys = scrub_config(read_text(cfg.path).removeprefix(MARK))
    except (OSError, UnreadableError, ValueError) as exc:
        report.problems.append(f"{cfg.path}: {exc}")
        return {}
    report.secrets_left_out += [f"{CONFIG}: {key}" for key in keys]
    report.config = True
    return {CONFIG: text}


def _playlists(cfg: MusicConfig, report: BackupReport) -> dict[str, str]:
    texts: dict[str, str] = {}
    for path in sorted(cfg.playlists_dir.glob("*.m3u8")):
        try:
            entries = M3U.read(path)
            if problem := name_problem(path.name) or name_problem(path.stem):
                raise ValueError(problem)
        except (OSError, UnreadableError, ValueError) as exc:
            report.problems.append(f"{path}: {exc}")
            continue
        portable = [PlaylistEntry(e.duration, e.label, f"../tracks/{e.filename}") for e in entries]
        texts[f"playlists/{path.name}"] = M3U.dumps(portable)
        report.playlists += 1
    return texts


def _themes(cfg: MusicConfig, report: BackupReport) -> dict[str, str]:
    """Those of the user, also when they were made with a newer version."""
    texts: dict[str, str] = {}
    for theme in themes(cfg):
        if not theme.own:
            continue
        if problem := theme.problem or name_problem(theme.path.name) or name_problem(theme.name):
            report.problems.append(f"{theme.path}: {problem}")
            continue
        texts[f"{THEMES}/{theme.path.name}"] = text_of(read_theme(theme.path.resolve()))
        report.themes += 1
    return texts


def _state(cfg: MusicConfig, logins: list[Path], report: BackupReport) -> dict[str, str]:
    left_out = {p.resolve() for p in logins}
    texts: dict[str, str] = {}
    for path in sorted(cfg.state_dir.glob("*.json*")):
        if not is_state(path.name) or path.resolve() in left_out:
            continue
        try:
            text = read_text(path)
            parse_state(path.name, text)
        except (OSError, UnreadableError, ValueError) as exc:
            report.problems.append(f"{path}: {exc}")
            continue
        texts[f"state/{path.name}"] = text
        report.state.append(path.name)
    return texts


def _tracks(cfg: MusicConfig, audio: bool, report: BackupReport) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for path in sorted(cfg.tracks_dir.iterdir()) if cfg.tracks_dir.is_dir() else []:
        is_audio = path.suffix.lower() in AUDIO_EXTENSIONS
        if path.suffix.lower() not in TRACK_SUFFIXES or not path.is_file() or (is_audio and not audio):
            continue
        if problem := name_problem(path.name):
            report.problems.append(f"{path}: {problem}")
            continue
        files[f"tracks/{path.name}"] = path
        report.audio += is_audio
        report.lyrics += not is_audio
    return files


def _pictures(cfg: MusicConfig) -> dict[str, Path]:
    """Of the playlists. A damaged list of them is named by `_state`."""
    try:
        covers = PlaylistCovers(cfg.state_dir)
    except DamagedFileError as exc:
        log.debug("No pictures of playlists: %s", exc)
        return {}
    return {f"{PICTURES}/{path.name}": path for name in covers.images if (path := covers.of(name))}


def _collect(cfg: MusicConfig, audio: bool, report: BackupReport) -> tuple[dict[str, str], dict[str, Path]]:
    """`(texts, files)` by archive name; what cannot be read goes to `report.problems`."""
    logins = [SECRETS_PATH.expanduser(), auth_file(cfg), session_path(cfg)]
    report.secrets_left_out = [str(p) for p in logins if p.is_file()]
    texts = _config(cfg, report) | _playlists(cfg, report) | _themes(cfg, report)
    texts |= _state(cfg, logins, report)
    return texts, _tracks(cfg, audio, report) | _pictures(cfg)


def _write_archive(tmp: Path, texts: dict[str, str], files: dict[str, Path], progress: StepProgress) -> None:
    """Audio is compressed already."""
    with (
        open(tmp, "xb", opener=private) as raw,
        zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as zf,
    ):
        listing: dict[str, dict[str, float]] = {}
        for name, text in texts.items():
            zf.writestr(name, text)
            listing[name] = {"size": zf.getinfo(name).file_size}
        for done, (name, path) in enumerate(files.items(), start=1):
            mtime = path.stat().st_mtime
            stored = path.suffix.lower() in AUDIO_EXTENSIONS
            zf.write(path, name, zipfile.ZIP_STORED if stored else None)
            listing[name] = {"size": zf.getinfo(name).file_size, "mtime": mtime}
            progress(done, len(files), path.name)
        about = {"format": FORMAT, "tarab": __version__, "created": datetime.now(UTC).isoformat()}
        zf.writestr(MANIFEST, json.dumps({**about, "files": listing}, ensure_ascii=False, indent=1))


def create_backup(
    cfg: MusicConfig,
    target: Path,
    audio: bool = False,
    dry_run: bool = False,
    progress: StepProgress = no_progress,
) -> BackupReport:
    """
    Write a backup of the library to `target` (mode 0600; appears only once complete).

    Raises:
        UsageError: If `target` exists.
    """
    if target.exists():
        raise UsageError(f"{target} already exists; not overwriting.")
    report = BackupReport(str(target))
    texts, files = _collect(cfg, audio, report)
    foreign = sum(sanitize_filename(Path(n).name) != Path(n).name for n in [*texts, *files])
    if foreign:
        log.warning("Not allowed on Windows: %s in this backup.", count(foreign, "file name"))
    if dry_run:
        return report
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp")
    remove(tmp, missing_ok=True)
    try:
        _write_archive(tmp, texts, files, progress)
        to_drive(tmp)
        replace(tmp, target)
    finally:
        remove(tmp, missing_ok=True)
    return report
