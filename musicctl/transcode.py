"""Converting one audio file with ffmpeg to a smaller or more compatible format, keeping tags and cover."""

from __future__ import annotations

import base64
import hashlib
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mutagen
from mutagen import MutagenError
from mutagen.flac import Picture
from mutagen.id3 import APIC, ID3
from mutagen.mp4 import MP4Cover
from mutagen.oggopus import OggOpus

from .core import jobs
from .core.fsutil import link_or_copy
from .errors import MusicctlError
from .platform.files import remove, replace
from .smart.tags import read_tags

ENCODERS = {"opus": "libopus", "mp3": "libmp3lame"}
MAX_KBPS = {"opus": 510, "mp3": 320}
VBR_SLACK = 1.1  # a "128k" VBR file averages up to about 140k; re-encoding it would only lose quality
# Syncthing never sends files called ".syncthing.*.tmp", so phones do not receive unfinished ones.
TMP_PREFIX = ".syncthing.musicctl-"


@dataclass(frozen=True)
class Profile:
    """Target codec and bitrate, e.g. `opus 128k`."""

    codec: str
    kbps: int

    @property
    def suffix(self) -> str:
        """File extension of converted files."""
        return f".{self.codec}"

    def __str__(self) -> str:
        return f"{self.codec} {self.kbps}k"


def parse_profile(raw: str) -> Profile:
    """
    `"opus 128k"` or `"mp3 320k"`.

    Raises:
        ValueError: For any other text or an impossible bitrate.
    """
    match = re.fullmatch(r"(opus|mp3)\s+(\d+)k", raw.strip().lower())
    if match is None or not 8 <= int(match[2]) <= MAX_KBPS[match[1]]:
        raise ValueError(f'Invalid transcode profile {raw!r}: use e.g. "opus 128k" or "mp3 320k"')
    return Profile(match[1], int(match[2]))


def convert(src: Path, dest: Path, profile: Profile) -> None:
    """
    Make `dest` a version of `src` in `profile`; `dest` only ever holds a complete file.

    A source already in the target format at or below the target bitrate is linked or copied.

    Raises:
        MusicctlError: If ffmpeg cannot convert the file.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == profile.suffix and 0 < read_tags(src).bitrate <= profile.kbps * VBR_SLACK:
        remove(dest, missing_ok=True)
        link_or_copy(src, dest)
        return
    tmp = dest.with_name(f"{TMP_PREFIX}{hashlib.md5(dest.name.encode()).hexdigest()}.tmp")
    try:
        _ffmpeg(src, tmp, profile)
        _copy_tags(src, tmp, profile)
        replace(tmp, dest)
    finally:
        remove(tmp, missing_ok=True)


def _ffmpeg(src: Path, out: Path, profile: Profile) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise MusicctlError("ffmpeg not found")
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(src), "-map", "0:a:0"]
    cmd += ["-map_metadata", "0", "-map_metadata", "0:s:a:0"]  # Ogg files keep their tags on the stream
    cmd += ["-threads", "1", "-c:a", ENCODERS[profile.codec], "-b:a", f"{profile.kbps}k"]
    proc = jobs.run([*cmd, "-f", profile.codec, str(out)], capture_output=True, errors="replace")
    if proc.returncode != 0:
        reason = (proc.stderr.strip().splitlines() or [f"exit code {proc.returncode}"])[-1]
        raise MusicctlError(f"ffmpeg could not convert {src.name}: {reason}")


def _pictures(audio: Any) -> list[Picture]:
    """Embedded pictures of any supported file."""
    tags = audio.tags if audio.tags is not None else {}
    if isinstance(tags, ID3):
        return [_picture(p.data, p.mime, int(p.type)) for p in tags.getall("APIC")]
    if "covr" in tags:
        mimes = {MP4Cover.FORMAT_PNG: "image/png"}
        return [_picture(bytes(c), mimes.get(c.imageformat, "image/jpeg")) for c in tags["covr"]]
    embedded = [Picture(base64.b64decode(raw)) for raw in tags.get("metadata_block_picture", [])]
    return [*getattr(audio, "pictures", []), *embedded]


def _picture(data: bytes, mime: str, kind: int = 3) -> Picture:
    picture = Picture()
    picture.data, picture.mime, picture.type = data, mime, kind
    return picture


def _copy_tags(src: Path, out: Path, profile: Profile) -> None:
    """Add what ffmpeg drops: cover art, several values per tag, and ID3 frames it does not know."""
    try:
        source, easy = mutagen.File(src), mutagen.File(src, easy=True)
        pictures = _pictures(source) if source is not None else []
    except (MutagenError, ValueError):  # ffmpeg understood the file better; keep what it copied
        return
    if source is None or source.tags is None:
        return
    if profile.codec == "mp3":
        id3 = ID3() if isinstance(source.tags, ID3) else ID3(out)
        if isinstance(source.tags, ID3):
            for frame in source.tags.values():
                id3.add(frame)
        else:
            for p in pictures:
                id3.add(APIC(encoding=3, mime=p.mime, type=p.type, desc="", data=p.data))
        id3.save(out)
        return
    opus = OggOpus(out)
    for key in ("artist", "albumartist", "genre"):
        values = (easy.tags.get(key) if easy is not None and easy.tags else None) or []
        if len(values) > 1:
            opus[key] = [str(v) for v in values]
    for key in [k for k in opus if k.startswith("lyrics-")]:  # ffmpeg before 7 writes "lyrics-eng"
        opus["lyrics"] = opus[key]
        del opus[key]
    if pictures:
        opus["metadata_block_picture"] = [base64.b64encode(p.write()).decode("ascii") for p in pictures]
    opus.save()
