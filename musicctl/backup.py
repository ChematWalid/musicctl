"""
Portable backups: one zip with playlists, pins, state, lyrics files, config and optionally audio.

Layout: `backup.json` (format, date, size and time of every file), `config.toml`,
`playlists/<name>.m3u8` (entries written as `../tracks/<file>`), `state/*.json` and
`tracks/<file>`. Secrets and rebuildable caches are never included.

A restore checks the whole archive before it changes anything, and merges: playlists, pins and
audio that exist only on this machine stay.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import stat
import tomllib
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from . import __version__
from .core.config import MusicConfig, config_from_dict
from .core.fsutil import atomic_write_text
from .core.lock import library_lock
from .core.merged import FILENAME as MERGED
from .core.models import PlaylistEntry
from .core.naming import AUDIO_EXTENSIONS, sanitize_filename
from .core.progress import StepProgress, no_progress
from .core.secrets import SECRET_KEY, SECRETS_PATH, URL_LOGIN
from .core.store import PlaylistStore
from .core.toml import dump_toml
from .errors import MusicctlError, UsageError
from .formats.m3u import M3U
from .history.lastfm import session_path
from .history.mpris import FILENAME as PLAYS
from .services.last_played import FILENAME as LAST_PLAYED
from .services.ytmusic import auth_file
from .smart.tags import CACHE_FILENAME as TAGS_CACHE
from .ui.plural import count

log = logging.getLogger("musicctl")

FORMAT = 1
MANIFEST = "backup.json"
CONFIG = "config.toml"
PINS = "local_additions.json"
INDEX = "tracks_index.json"
SCROBBLES = "scrobble_state.json"
TRACK_SUFFIXES = AUDIO_EXTENSIONS | {".lrc"}
MAX_TEXT_BYTES = 64 * 1024**2

# serve.json holds the access token of a running `musicctl serve`
_SECRET_FILE = re.compile(r"session|auth|token|secret|passw|cookie|credential|^serve\.json$", re.IGNORECASE)
_SECRET_ASSIGNMENT = re.compile(  # key = value, also in comments and inline tables
    r"""((?:^|[{,.#])\s*(["']?)[\w -]*(?:secret|passw|token|api[_-]?key)[\w -]*\2\s*=\s*)"""
    r"""("(?:\\.|[^"\\\n])*"|'[^'\n]*'|[^\s,}\]#"']+)""",
    re.IGNORECASE | re.MULTILINE,
)
_SECRET_OPTION = re.compile(  # in extra_args: ["--client-secret", "x"] or "--password=x"
    r"""(--[\w-]*(?:secret|passw|token|api-?key)[\w-]*(?:=|["']\s*,\s*["']))[^"'\s]+""", re.IGNORECASE
)
_PATH_KEYS = {"dir", "config", "auth_file", "mpd_playlists_dir"}

type KeyPath = tuple[str, ...]


# ---- Shared rules ---------------------------------------------------------------------


def name_problem(name: str) -> str:
    """Why `name` cannot be a file name in a backup ("" when it can): it must be one safe path part."""
    if name in ("", ".", "..") or re.search(r"[/\\\x00-\x1f]", name):
        return "not a plain file name"
    if os.name == "nt" and sanitize_filename(name) != name:
        return "not a valid Windows file name"
    try:
        name.encode()
    except UnicodeEncodeError:
        return "not valid Unicode"
    return ""


def _is_state(name: str) -> bool:
    """Whether a state file belongs in a backup (not a cache, a login, or full of paths of this machine)."""
    hidden = (
        name.startswith(".") or name in (TAGS_CACHE, LAST_PLAYED) or _SECRET_FILE.search(name) is not None
    )
    return (name.endswith(".json") and not hidden) or name == PLAYS


def _leaves(table: dict[str, Any], prefix: KeyPath = ()) -> Iterator[tuple[KeyPath, Any]]:
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _leaves(value, (*prefix, key))
        else:
            yield (*prefix, key), value


def _is_path(key: KeyPath) -> bool:
    """Settings that name a place on one machine."""
    return key[0] == "paths" or key[-1] in _PATH_KEYS


# ---- Backup -----------------------------------------------------------------------------


@dataclass
class BackupReport:
    """What a backup contains and what it leaves out."""

    file: str
    playlists: int = 0
    lyrics: int = 0
    audio: int = 0
    state: list[str] = field(default_factory=list)
    config: bool = False
    secrets_left_out: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _without_secrets(text: str) -> str:
    return URL_LOGIN.sub("", _SECRET_OPTION.sub(r"\1", _SECRET_ASSIGNMENT.sub(r'\1""', text)))


def scrub_config(text: str) -> tuple[str, list[str]]:
    """
    Config text with every secret value emptied (comments included), and the names of those keys.

    Raises:
        ValueError: If a secret is written in a way that could not be removed.
    """
    clean = _without_secrets(text)
    after = dict(_leaves(tomllib.loads(clean)))
    left = [".".join(k) for k, v in after.items() if SECRET_KEY.search(k[-1]) and v]
    if left:
        raise ValueError(f"cannot remove the secret {', '.join(left)}; move it to {SECRETS_PATH}")
    return clean, [".".join(k) for k, v in _leaves(tomllib.loads(text)) if after.get(k) != v]


def _collect(cfg: MusicConfig, audio: bool, report: BackupReport) -> tuple[dict[str, str], dict[str, Path]]:
    """`(texts, files)` by archive name; what cannot be read goes to `report.problems`."""
    texts: dict[str, str] = {}
    login_files = [SECRETS_PATH.expanduser(), auth_file(cfg), session_path(cfg)]
    report.secrets_left_out = [str(p) for p in login_files if p.is_file()]
    if cfg.path is not None and cfg.path.is_file():
        try:
            texts[CONFIG], keys = scrub_config(cfg.path.read_text(encoding="utf-8"))
            report.secrets_left_out += [f"{CONFIG}: {key}" for key in keys]
            report.config = True
        except (OSError, ValueError) as exc:
            report.problems.append(f"{cfg.path}: {exc}")

    for path in sorted(cfg.playlists_dir.glob("*.m3u8")):
        try:
            entries = M3U.read(path)
            if problem := name_problem(path.name) or name_problem(path.stem):
                raise ValueError(problem)
        except (OSError, ValueError) as exc:
            report.problems.append(f"{path}: {exc}")
            continue
        portable = [PlaylistEntry(e.duration, e.label, f"../tracks/{e.filename}") for e in entries]
        texts[f"playlists/{path.name}"] = M3U.dumps(portable)
        report.playlists += 1

    logins = {p.resolve() for p in login_files}
    for path in sorted(cfg.state_dir.glob("*.json*")):
        if not _is_state(path.name) or path.resolve() in logins:
            continue
        try:
            texts[f"state/{path.name}"] = path.read_text(encoding="utf-8")
            _parse_state(path.name, texts[f"state/{path.name}"])
            report.state.append(path.name)
        except (OSError, ValueError) as exc:
            texts.pop(f"state/{path.name}", None)
            report.problems.append(f"{path}: {exc}")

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
    return texts, files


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
    tmp.unlink(missing_ok=True)
    try:
        with (
            open(tmp, "xb", opener=_private) as raw,
            zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as zf,
        ):
            listing: dict[str, dict[str, float]] = {}
            for name, text in texts.items():
                zf.writestr(name, text)
                listing[name] = {"size": zf.getinfo(name).file_size}
            for done, (name, path) in enumerate(files.items(), start=1):
                mtime = path.stat().st_mtime
                stored = path.suffix.lower() in AUDIO_EXTENSIONS  # already compressed
                zf.write(path, name, zipfile.ZIP_STORED if stored else None)
                listing[name] = {"size": zf.getinfo(name).file_size, "mtime": mtime}
                progress(done, len(files), path.name)
            about = {"format": FORMAT, "musicctl": __version__, "created": datetime.now(UTC).isoformat()}
            zf.writestr(MANIFEST, json.dumps({**about, "files": listing}, ensure_ascii=False, indent=1))
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return report


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)


# ---- Reading an archive -------------------------------------------------------------------


@dataclass
class Contents:
    """A checked archive."""

    config_text: str | None = None
    playlists: dict[str, list[PlaylistEntry]] = field(default_factory=dict)
    state: dict[str, dict[str, Any]] = field(default_factory=dict)
    tracks: dict[str, float] = field(default_factory=dict)  # filename -> modification time


def _parse_state(name: str, text: str) -> dict[str, Any]:
    """
    Parsed state file.

    Raises:
        ValueError: If it is not a JSON object, or names a file outside Tracks/.
    """
    if name == PLAYS:
        return _parse_plays(text)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    filenames: list[Any] = []
    if name == INDEX:
        filenames = list(data.values())
    elif name == MERGED:
        filenames = [*data, *data.values()]
    elif name == PINS:
        if not all(isinstance(p, dict) for pins in data.values() for p in pins):
            raise ValueError("unexpected contents")
        filenames = [p.get("file") for pins in data.values() for p in pins]
    elif name == SCROBBLES:
        for stamp in data.values():
            datetime.fromisoformat(str(stamp))
    for filename in filenames:
        if not isinstance(filename, str) or name_problem(filename):
            raise ValueError(f"invalid track name {filename!r}")
    return data


def _parse_plays(text: str) -> dict[str, Any]:
    """The readable lines of the `watch` journal, as keys, so that merging two journals drops repeats."""
    plays = {}
    for line in filter(None, text.splitlines()):
        try:
            datetime.fromisoformat(json.loads(line)["played_at"])
        except (ValueError, TypeError, KeyError):
            log.warning("Skipping an unreadable play in %s", PLAYS)
            continue
        plays[line] = True
    return plays


def _check_member(info: zipfile.ZipInfo) -> None:
    """Raises ValueError unless `info` is a regular file at one of the expected places."""
    folder, _, name = info.filename.rpartition("/")
    kind = stat.S_IFMT(info.external_attr >> 16)
    allowed = {
        "": name in (MANIFEST, CONFIG),
        "playlists": name.endswith(".m3u8") and not name_problem(name[: -len(".m3u8")]),
        "state": _is_state(name),
        "tracks": Path(name).suffix.lower() in TRACK_SUFFIXES,
    }
    if (
        info.orig_filename != info.filename
        or kind not in (0, stat.S_IFREG)
        or name_problem(name)
        or not allowed.get(folder, False)
    ):
        raise ValueError(f"unexpected entry {info.orig_filename!r}")
    if folder != "tracks" and info.file_size > MAX_TEXT_BYTES:
        raise ValueError(f"{info.filename} is too large")


def _check_listing(zf: zipfile.ZipFile) -> dict[str, dict[str, float]]:
    """Files named in `backup.json`, once they are known to match the archive exactly and be undamaged."""
    members = zf.infolist()
    for info in members:
        _check_member(info)
    names = [m.filename for m in members]
    if len(set(names)) != len(names):
        raise ValueError("the same file occurs twice")
    if MANIFEST not in names:
        raise ValueError("not a musicctl backup")
    about = json.loads(zf.read(MANIFEST))
    if about["format"] != FORMAT:
        raise ValueError(f"format {about['format']!r} needs another version of musicctl")
    listing: dict[str, dict[str, float]] = about["files"]
    found = {m.filename: m.file_size for m in members if m.filename != MANIFEST}
    if {name: item["size"] for name, item in listing.items()} != found:
        raise ValueError("files are missing or were changed")
    if damaged := zf.testzip():
        raise ValueError(f"{damaged} is damaged")
    return listing


def _read(zf: zipfile.ZipFile) -> Contents:
    listing = _check_listing(zf)
    contents = Contents()
    for name in listing:
        folder, _, base = name.rpartition("/")
        if folder == "tracks":
            mtime = float(listing[name]["mtime"])
            if not 0 <= mtime < 2**40:
                raise ValueError(f"{name} has an impossible date")
            contents.tracks[base] = mtime
            continue
        text = zf.read(name).decode("utf-8")
        if folder == "state":
            contents.state[base] = _parse_state(base, text)
        elif folder == "playlists":
            entries = M3U.loads(text)
            if bad := next((e.path_str for e in entries if name_problem(e.filename)), None):
                raise ValueError(f"{name} contains the path {bad!r}")
            contents.playlists[base[: -len(".m3u8")]] = entries
        else:
            tomllib.loads(text)
            contents.config_text = text
    return contents


def read_archive(zf: zipfile.ZipFile) -> Contents:
    """
    Check every byte and name in the archive.

    Raises:
        MusicctlError: If anything is damaged, unexpected or unsafe.
    """
    try:
        return _read(zf)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RuntimeError,  # encrypted entries, absurd nesting
        EOFError,
        OSError,
        zlib.error,
        zipfile.BadZipFile,
    ) as exc:
        raise MusicctlError(f"Cannot restore {zf.filename}: {exc}. Nothing was changed.") from exc


# ---- Config merging -----------------------------------------------------------------------


def merge_config(
    archived: dict[str, Any], local: dict[str, Any], with_paths: bool
) -> tuple[dict[str, Any], list[str]]:
    """
    The archived config with this machine's secrets and (unless `with_paths`) its own paths.

    Returns:
        The merged table and the names of archived path settings that were not used.
    """
    merged = copy.deepcopy(archived)
    public = dict(_leaves(tomllib.loads(_without_secrets(dump_toml(local)))))
    mine = {k: v for k, v in _leaves(local) if public.get(k) != v or (_is_path(k) and not with_paths)}
    unused = []
    for key, value in _leaves(archived):
        if _is_path(key) and not with_paths and mine.get(key) != value:
            unused.append(".".join(key))
            _table(merged, key).pop(key[-1])
    for key, value in mine.items():
        _table(merged, key)[key[-1]] = value
    return merged, unused


def _table(root: dict[str, Any], key: KeyPath) -> dict[str, Any]:
    """The table holding `key`, created when missing."""
    node = root
    for part in key[:-1]:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise ValueError(f"{part} is a table on one machine and a value on the other")
    return node


# ---- Restore --------------------------------------------------------------------------------


@dataclass
class RestoreReport:
    """What a restore changed."""

    playlists: list[str]
    state: list[str]
    lyrics: int
    audio_added: int
    audio_kept: int
    missing_audio: int
    config: str  # "restored", "unchanged" or "none"
    paths_not_used: list[str]
    playlists_dir: str
    safety_backup: str = ""


@dataclass
class Plan:
    """A checked restore: `cfg` is the configuration that applies afterwards."""

    contents: Contents
    cfg: MusicConfig
    new_config: str | None
    report: RestoreReport


def plan_restore(cfg: MusicConfig, zf: zipfile.ZipFile, with_paths: bool = False) -> Plan:
    """
    Check the archive and work out what a restore would do, changing nothing.

    Raises:
        MusicctlError: If the archive or the resulting config is not usable, or the disk is too small.
    """
    contents = read_archive(zf)
    new_cfg = cfg
    new_config: str | None = None
    unused: list[str] = []
    if contents.config_text is not None:
        archived = tomllib.loads(contents.config_text)
        try:
            merged, unused = merge_config(archived, cfg.raw, with_paths)
            if merged != cfg.raw:
                new_config = contents.config_text if merged == archived else dump_toml(merged)
            new_cfg = config_from_dict(merged)
            if new_config is not None and tomllib.loads(new_config) != merged:
                raise ValueError("its values cannot be written back")
        except (ValueError, TypeError, AttributeError) as exc:
            raise MusicctlError(
                f"The config in the backup is not valid: {exc}. Nothing was changed."
            ) from exc

    tracks = new_cfg.tracks_dir
    audio = {n for n in contents.tracks if Path(n).suffix.lower() in AUDIO_EXTENSIONS}
    kept = {n for n in audio if os.path.lexists(tracks / n)}
    needed = sum(zf.getinfo(f"tracks/{n}").file_size for n in contents.tracks if n not in kept)
    existing_parent = next(p for p in (tracks, *tracks.parents) if p.is_dir())
    if needed > shutil.disk_usage(existing_parent).free:
        raise MusicctlError(
            f"Not enough free space in {existing_parent} ({needed / 1024**2:.0f} MiB needed)."
        )
    wanted = {e.filename for entries in contents.playlists.values() for e in entries}
    report = RestoreReport(
        playlists=list(contents.playlists),
        state=list(contents.state),
        lyrics=len(contents.tracks) - len(audio),
        audio_added=len(audio - kept),
        audio_kept=len(kept),
        missing_audio=sum(n not in audio and not (tracks / n).is_file() for n in wanted),
        config="none" if contents.config_text is None else "restored" if new_config else "unchanged",
        paths_not_used=unused,
        playlists_dir=str(new_cfg.playlists_dir),
    )
    return Plan(contents, new_cfg, new_config, report)


def apply_restore(
    cfg: MusicConfig, zf: zipfile.ZipFile, plan: Plan, progress: StepProgress = no_progress
) -> RestoreReport:
    """Save the current state as a backup, then write the planned files (the caller holds the lock)."""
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
        _write_state(new.state_dir, plan.contents)
        store = PlaylistStore(new)
        for name, entries in plan.contents.playlists.items():
            _set_aside_if_unreadable(store.index_path(name), M3U.loads)
            local = [
                PlaylistEntry(e.duration, e.label, store.entry_for_path(new.tracks_dir / e.filename))
                for e in entries
            ]
            store.save(name, local)
    if plan.new_config is not None and cfg.path is not None:
        target = cfg.path.resolve()  # a symlinked config stays a symlink
        if target.is_file():
            _write_private(folder / f"config-{stamp}.toml", target.read_bytes())
        _write_private(target, plan.new_config.encode())
    return plan.report


def _write_private(path: Path, data: bytes) -> None:
    """Atomic write, readable only by the user (the config may hold a client secret)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)
    with open(tmp, "xb", opener=_private) as f:
        f.write(data)
    tmp.replace(path)


def _write_tracks(
    tracks_dir: Path, zf: zipfile.ZipFile, tracks: dict[str, float], progress: StepProgress
) -> None:
    """Add lyrics files and audio; audio that is already there stays as it is."""
    tracks_dir.mkdir(parents=True, exist_ok=True)
    tmp = tracks_dir / ".musicctl-restore.tmp"
    for done, (name, mtime) in enumerate(tracks.items(), start=1):
        target = tracks_dir / name
        if target.suffix.lower() in AUDIO_EXTENSIONS and os.path.lexists(target):
            continue
        tmp.unlink(missing_ok=True)
        try:
            with zf.open(f"tracks/{name}") as src, tmp.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            os.utime(tmp, (mtime, mtime))  # "date added" comes from the file time
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        progress(done, len(tracks), name)


def _set_aside_if_unreadable(path: Path, parse: Any) -> Any:
    """Parsed contents of `path`; a damaged file is renamed to `<name>.unreadable` (None then)."""
    if not path.is_file():
        return None
    try:
        return parse(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        aside = path.with_name(f"{path.name}.unreadable")
        log.warning("%s was unreadable (%s); kept as %s", path, exc, aside.name)
        path.replace(aside)
        return None


def _write_state(state_dir: Path, contents: Contents) -> None:
    no_pins: dict[str, dict[str, Any]] = {PINS: {}}
    for name, archived in (no_pins | contents.state).items():
        path = state_dir / name
        if not archived and not path.is_file():
            continue
        local = _set_aside_if_unreadable(path, _parse_plays if name == PLAYS else json.loads)
        merged = merge_state(name, local if isinstance(local, dict) else {}, archived, contents.playlists)
        text = "\n".join(merged) if name == PLAYS else json.dumps(merged, indent=2, ensure_ascii=False)
        atomic_write_text(path, text)


def merge_state(
    name: str, local: dict[str, Any], archived: dict[str, Any], playlists: dict[str, Any]
) -> dict[str, Any]:
    """Archived values win; entries only this machine has are kept."""
    if name == SCROBBLES:  # an older position would send the same plays twice
        newest = {
            k: max(local[k], archived[k], key=lambda s: datetime.fromisoformat(str(s)))
            for k in local.keys() & archived.keys()
        }
        return {**local, **archived, **newest}
    if name == PINS:  # pins of a restored playlist belong to it, also when it had none
        return {**{k: v for k, v in local.items() if k not in playlists}, **archived}
    return _deep_merge(local, archived)


def _deep_merge(local: dict[str, Any], archived: dict[str, Any]) -> dict[str, Any]:
    merged = {**local, **archived}
    for key in local.keys() & archived.keys():
        if isinstance(local[key], dict) and isinstance(archived[key], dict):
            merged[key] = _deep_merge(local[key], cast("dict[str, Any]", archived[key]))
    return merged
