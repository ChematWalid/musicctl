"""
Device folder for phones/players synced with Syncthing (or any copy tool).

Layout: `<dir>/Tracks/<audio>` (original files, hardlinked when possible) and
`<dir>/<playlist>.m3u8` with relative `Tracks/...` paths, which Android players
(Poweramp, Musicolet, Gonemad...) read after a media scan.

With `transcode = "opus 128k"` the device gets converted files instead. `export` only writes the
playlist, so edits stay fast; `refresh` (once per command) converts what is new or changed. What
each converted file was made from is remembered in `<state_dir>/device/converted.json`, and which
original files are musicctl's own in `copied.json`: a stick or phone may have had songs before.
"""

from __future__ import annotations

import logging
import os
from collections import Counter
from collections.abc import Callable
from concurrent.futures import as_completed
from pathlib import Path

from mutagen import MutagenError

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text, link_or_copy
from ..core.jobs import JobThreads
from ..core.lock import LibraryBusyError, library_lock
from ..core.models import PlaylistEntry
from ..core.naming import AUDIO_EXTENSIONS
from ..errors import MusicctlError, SettingError
from ..formats.m3u import M3U
from ..platform.files import remove
from ..platform.programs import find_program
from ..transcode import TMP_PREFIX, Profile, convert, parse_profile
from ..ui.plural import count
from .base import SINKS, options, without_folder
from .device_files import ConvertedFiles, CopiedFiles

log = logging.getLogger("musicctl")

SAVE_EVERY = 25
WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2))
"""Half the cores: the computer stays usable."""


def device_names(cfg: MusicConfig, profile: Profile | None) -> Callable[[str], str]:
    """
    Maps library filenames to device filenames. When `A.mp3` and `A.flac` would both become
    `A.opus`, they are called `A (mp3).opus` and `A (flac).opus`.
    """
    if profile is None:
        return lambda filename: filename
    library = os.listdir(cfg.tracks_dir) if cfg.tracks_dir.is_dir() else []
    stems = Counter(Path(n).stem.casefold() for n in library if Path(n).suffix.lower() in AUDIO_EXTENSIONS)

    def rename(filename: str) -> str:
        path = Path(filename)
        if path.suffix.lower() == profile.suffix:
            return filename
        shared = stems[path.stem.casefold()] > 1
        return f"{path.stem} ({path.suffix[1:]}){profile.suffix}" if shared else path.stem + profile.suffix

    return rename


class DeviceSink:
    """
    `[sinks.device] dir = "~/Sync/Phone/Music"`, optional `playlists = ["Liked", ...]` and
    `transcode = "opus 128k"` (opt-in).
    """

    name = "device"
    description = "Phone/device folder with audio (original or converted) + relative .m3u8 (Syncthing)"

    def _dir(self, cfg: MusicConfig) -> Path | None:
        raw = options(cfg, "device").get("dir")
        return Path(str(raw)).expanduser() if raw else None

    def _in_scope(self, cfg: MusicConfig, playlist: str) -> bool:
        wanted = options(cfg, "device").get("playlists")
        return not wanted or playlist in [str(p) for p in wanted]

    def profile(self, cfg: MusicConfig) -> Profile | None:
        """`transcode`, or None to keep the original files."""
        raw = options(cfg, "device").get("transcode")
        try:
            return parse_profile(str(raw)) if raw else None
        except ValueError as exc:
            raise SettingError("sinks.device.transcode", f"cannot be used: {exc}") from exc

    def default_enabled(self, cfg: MusicConfig) -> bool:
        """Off by default; needs `dir`."""
        return False

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        """Write the relative playlist; without `transcode` also copy missing audio into `<dir>/Tracks`."""
        root = self._dir(cfg)
        if root is None or dry_run or not self._in_scope(cfg, playlist):
            return
        profile = self.profile(cfg)
        if profile is None:
            self._add_originals(cfg, root / "Tracks", entries)
        self._write_playlist(root, playlist, entries, device_names(cfg, profile))

    def _write_playlist(
        self, root: Path, playlist: str, entries: list[PlaylistEntry], rename: Callable[[str], str]
    ) -> None:
        renamed = [PlaylistEntry(e.duration, e.label, f"Tracks/{rename(e.filename)}") for e in entries]
        atomic_write_text(root / f"{playlist}.m3u8", M3U.dumps(renamed))

    def _add_originals(self, cfg: MusicConfig, tracks: Path, entries: list[PlaylistEntry]) -> None:
        """
        A copy that is left from when `transcode` was set is forgotten, and one of a song that was changed is made anew.

        A hard link to a song is ours, also when an older musicctl did not note it.
        """
        if tracks.resolve() == cfg.tracks_dir:
            return
        converted, copied = ConvertedFiles(cfg.state_dir), CopiedFiles(cfg.state_dir)
        replaced = False
        ours = {}
        for e in entries:
            src, dest = cfg.tracks_dir / e.filename, tracks / e.filename
            if not src.is_file():
                continue
            if converted.items.pop(str(dest), None):
                remove(dest, missing_ok=True)
                replaced = True
            if dest.exists() and not dest.samefile(src) and copied.is_outdated(src, dest):
                remove(dest)
            if not dest.exists():
                link_or_copy(src, dest)
                ours[dest] = src
            elif dest.samefile(src):
                ours[dest] = src
        copied.add(ours)
        if replaced:
            converted.save()

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        """Convert new and changed tracks of `playlists`, then delete audio no device playlist uses."""
        root = self._dir(cfg)
        if dry_run:
            return False
        if root is None:
            return without_folder(self.name)
        if (root / "Tracks").resolve() == cfg.tracks_dir:
            log.error(
                "[sinks.device] dir is the library itself (%s); choose another folder.",
                root,
                extra={"action": "edit_settings"},
            )
            return False
        profile = self.profile(cfg)
        try:
            with library_lock(cfg.state_dir / "device", timeout=0):
                failed = self._convert(cfg, root, playlists, profile) if profile else []
                self._prune(cfg, root, keep_stems={src.stem for src in failed})
        except LibraryBusyError:
            log.warning(
                "Another musicctl is updating the device folder: refresh it later.",
                extra={"action": "refresh_players"},
            )
            return False
        return not failed

    def _convert(self, cfg: MusicConfig, root: Path, playlists: list[str], profile: Profile) -> list[Path]:
        """
        Bring the converted audio of `playlists` up to date; returns the sources that failed.

        The playlist is written again, since `transcode` may have changed since the export.
        """
        tracks = root / "Tracks"
        for leftover in tracks.glob(f"{TMP_PREFIX}*.tmp"):
            remove(leftover)
        rename = device_names(cfg, profile)
        converted = ConvertedFiles(cfg.state_dir)
        stale: dict[Path, Path] = {}
        for name in playlists:
            index = cfg.playlists_dir / f"{name}.m3u8"
            if not index.is_file() or not self._in_scope(cfg, name):
                continue
            entries = M3U.read(index)
            self._write_playlist(root, name, entries, rename)
            for e in entries:
                src, dest = cfg.tracks_dir / e.filename, tracks / rename(e.filename)
                if src.is_file() and not converted.is_current(src, dest, profile):
                    stale[dest] = src
        if stale and find_program("ffmpeg") is None:
            log.error(
                "Converting songs for the device needs ffmpeg, which is not installed.",
                extra={"action": "install_programs"},
            )
            return list(stale.values())
        return self._run(stale, profile, converted) if stale else []

    def _run(self, stale: dict[Path, Path], profile: Profile, converted: ConvertedFiles) -> list[Path]:
        """After Ctrl+C only running files are finished, and what is done stays."""
        log.info("Converting %s to %s for the device...", count(len(stale), "song"), profile)
        failed: list[Path] = []

        def work(src: Path, dest: Path) -> list[str | int]:
            """The version is taken before converting: a later edit must count as new."""
            version = converted.version(src, profile)
            convert(src, dest, profile)
            return [*version, dest.stat().st_size]

        pool = JobThreads(WORKERS)
        try:
            jobs = {pool.submit(work, src, dest): (src, dest) for dest, src in stale.items()}
            for done, job in enumerate(as_completed(jobs), start=1):
                src, dest = jobs[job]
                try:
                    converted.items[str(dest)] = job.result()
                except (MusicctlError, MutagenError, OSError) as exc:
                    log.warning("Not converted for the device: %s: %s", src.name, exc)
                    failed.append(src)
                if done % SAVE_EVERY == 0:
                    converted.save()
                    log.info("Converted %d/%d", done, len(stale))
        finally:
            pool.shutdown(cancel_futures=True)
            converted.save()
        return failed

    def _prune(self, cfg: MusicConfig, root: Path, keep_stems: set[str]) -> None:
        """Delete our own audio that no device playlist references, except older versions of `keep_stems`."""
        converted, copied = ConvertedFiles(cfg.state_dir).items, CopiedFiles(cfg.state_dir).items
        referenced = {e.filename for pl in root.glob("*.m3u8") for e in M3U.read(pl)}
        tracks = root / "Tracks"
        for path in tracks.iterdir() if tracks.is_dir() else []:
            unused = path.name not in referenced and path.stem not in keep_stems
            if path.suffix.lower() not in AUDIO_EXTENSIONS or not unused:
                continue
            made = {*copied.get(str(path), [])[-1:], *converted.get(str(path), [])[-1:]}
            if self._is_ours(cfg, path, made):
                log.info("Removing %s from device folder (no longer in any playlist)", path.name)
                remove(path)

    @staticmethod
    def _is_ours(cfg: MusicConfig, path: Path, made: set[int | str]) -> bool:
        """
        Whether `path` still has one of the sizes that it was `made` with, or is a song that the library has too.

        An older musicctl did not note its copies, and a hard link changes with the tags in the library.
        """
        size, song = path.stat().st_size, cfg.tracks_dir / path.name
        return size in made or (song.is_file() and song.stat().st_size == size)

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        """Delete the device playlist (its audio is pruned on the next refresh)."""
        root = self._dir(cfg)
        if root is not None and not dry_run:
            remove(root / f"{playlist}.m3u8", missing_ok=True)


SINKS.register("device", DeviceSink())
