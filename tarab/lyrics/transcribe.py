"""
Last resort for songs without lyrics anywhere: whisper.cpp writes a machine-made `.lrc`.

Only the `.lrc` sidecar is written, with `MACHINE_TAG` as its first line; audio tags stay untouched,
so `lyrics fix` can tell these lyrics from real ones and replace them.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from ..core import jobs
from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..core.lock import library_lock
from ..core.naming import fold
from ..core.progress import StepProgress, no_progress
from ..download.tools import find_bin
from ..errors import SettingError, TarabError
from ..platform.files import read_bytes
from ..platform.processes import low_priority
from ..platform.programs import find_program
from .files import MACHINE_TAG, sidecar, words_path
from .fix import state_of
from .lrc import LyricLine, render
from .origins import Origins

log = logging.getLogger("tarab")

WHISPER_CLI = "whisper-cli"
"""The program when nothing else is set."""

MAX_THREADS = 4
LOOP_REPEATS = 5
"""A line repeated this often in a row is a decoder loop, not a chorus."""

_NON_SPEECH = re.compile(r"\[[^\]]*\]|^\W*(?:\([^)]*\)|\*[^*]*\*)\W*$")
"""Anywhere "[Music]", or a whole segment like "(upbeat music)" or "*applause*" is no speech."""
_PART_OF_FFMPEG = re.compile(r"^\[[^\]]* @ [^\]]*\] ")
"""Where in ffmpeg a message comes from, such as "[in#0 @ 0x55d2848f0a80] "."""
_CREDITS = re.compile(
    r"amara\.org|\bsubtitles? by\b|\bsubtitled by\b|\bcaptions? by\b|\btranscri(?:bed|ption) by\b"
    r"|sous-titr(?:es|age)|untertitel|ترجمة نانسي|اشتركوا في القناة"
    r"|^(?:thanks|thank you)(?: so much| very much)? for watching\W*$",
    re.IGNORECASE,
)
_SILENCE_FILLERS = {"you", "thank you", "thanks", "bye", "so", "شكرا"}
"""What Whisper says over silence."""


@dataclass(frozen=True)
class Whisper:
    """The programs, model and language used for a run."""

    cli: str
    model: Path
    ffmpeg: str
    language: str = "auto"

    @classmethod
    def from_config(cls, cfg: MusicConfig, language: str = "auto") -> Whisper:
        """
        Settings from `[lyrics] whisper_cli` / `whisper_model`.

        Raises:
            SettingError: If whisper-cli or the model file is missing (nothing is ever downloaded).
        """
        section = cfg.section("lyrics")
        name = str(section.get("whisper_cli", WHISPER_CLI))
        cli = find_program(os.path.expanduser(name))
        if cli is None:
            raise SettingError(
                "lyrics.whisper_cli",
                f"names '{name}', which is not found. Install whisper.cpp "
                "(https://github.com/ggml-org/whisper.cpp), or choose its program whisper-cli.",
            )
        configured = str(section.get("whisper_model", ""))
        model = Path(configured).expanduser()
        if not model.is_file():
            problem = f"{model} does not exist" if configured else "it is not set"
            raise SettingError(
                "lyrics.whisper_model",
                f"must name a whisper.cpp model file, but {problem}. "
                "Download one, e.g. ggml-small.bin, from https://huggingface.co/ggerganov/whisper.cpp",
            )
        return cls(cli, model, find_bin("ffmpeg"), language)

    def transcribe(self, path: Path) -> list[LyricLine]:
        """
        Timed lines heard in `path`, without known hallucinations (empty when nothing real remains).

        `-mc 0`: without the previous text as context, a wrong line is far less often repeated forever. There
        is no `--suppress-nst`, which turns "(buzzing)" over noise into invented words. whisper.cpp may cut a
        multi-byte character in two.
        """
        with TemporaryDirectory(prefix="tarab-") as tmp:
            wav, out = Path(tmp, "audio.wav"), Path(tmp, "out")
            to_wav = ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le"]
            _run_quietly([self.ffmpeg, "-nostdin", "-v", "error", "-i", str(path), *to_wav, str(wav)])
            threads = max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2))
            files = ["-m", str(self.model), "-f", str(wav), "-of", str(out)]
            result = out.with_suffix(".json")
            options = ["-l", self.language, "-t", str(threads), "-mc", "0", "-np", "-oj"]
            errors = _run_quietly([self.cli, *files, *options])
            if not result.is_file():
                raise TarabError(f"whisper-cli wrote no result: {errors}")
            data = json.loads(read_bytes(result).decode("utf-8", errors="replace"), strict=False)
        if not data["model"]["multilingual"] and self.language not in ("en", "english"):
            raise SettingError(
                "lyrics.whisper_model",
                f"names {self.model.name}, which only knows English: use another model or --language en",
            )
        return clean([LyricLine(int(s["offsets"]["from"]), s["text"]) for s in data["transcription"]])


def _run_quietly(cmd: list[str]) -> str:
    """
    Run `cmd` at the lowest priority and return its stderr; raise with its last line if it fails.

    whisper-cli prints its whole help after "error: ...".
    """
    proc = jobs.run(cmd, capture_output=True, errors="replace", **low_priority())
    errors = proc.stderr.strip()
    if proc.returncode != 0:
        lines = [line for line in errors.splitlines() if "error" in line.lower()] or errors.splitlines()[-1:]
        why = _PART_OF_FFMPEG.sub("", " ".join(lines[:1]))
        raise TarabError(f"{Path(cmd[0]).name} failed ({proc.returncode}): {why}")
    return errors


def clean(lines: list[LyricLine]) -> list[LyricLine]:
    """Drop what Whisper is known to invent: sound descriptions, subtitle credits, endless repeats."""
    runs: list[list[LyricLine]] = []
    for line in lines:
        text = " ".join(_NON_SPEECH.sub(" ", line.text).replace("\ufffd", "").strip(" ♪♫*-").split())
        if not re.search(r"\w", text) or _CREDITS.search(text):
            continue
        if runs and _key(runs[-1][0].text) == _key(text):
            runs[-1].append(LyricLine(line.ms, text))
        else:
            runs.append([LyricLine(line.ms, text)])
    heard = {_key(run[0].text) for run in runs}
    if heard <= _SILENCE_FILLERS or (len(heard) == 1 and len(runs[0]) >= LOOP_REPEATS):
        return []
    return [line for run in runs for line in (run[:1] if len(run) >= LOOP_REPEATS else run)]


def _key(text: str) -> str:
    return " ".join(re.findall(r"\w+", fold(text)))


def skip_reason(path: Path, force: bool, origins: Origins, asked: bool = False) -> str:
    """
    Why `path` must not be transcribed ("" when it may be); `force` only redoes machine-made lyrics.

    For `asked` see `Origins.refuses`.
    """
    if why := origins.refuses(path, asked):
        return why
    state = state_of(path)
    if state == "machine":
        return "" if force else "already transcribed (--force redoes it)"
    return "has lyrics" if state != "missing" or words_path(path).is_file() else ""


@dataclass
class TranscribeReport:
    """Filenames by outcome."""

    written: list[str] = field(default_factory=list)
    no_speech: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)


def transcribe_all(
    cfg: MusicConfig,
    whisper: Whisper,
    files: list[Path],
    report: TranscribeReport,
    why_not: Callable[[Path], str],
    lock_timeout: float = 10.0,
    progress: StepProgress = no_progress,
) -> None:
    """
    Transcribe `files` one by one into `report`; the library is locked only while a result is written.

    Each file is looked at again then with `why_not` (see `skip_reason`), since a sync may have found real lyrics
    meanwhile.
    """
    for done, path in enumerate(files):
        progress(done, len(files), f"Transcribing: {path.name}")
        try:
            lines = whisper.transcribe(path)
            if not lines:
                report.no_speech.append(path.name)
                continue
            with library_lock(cfg.state_dir, timeout=lock_timeout):
                if reason := why_not(path):
                    report.skipped[path.name] = reason
                    continue
                atomic_write_text(sidecar(path), f"{MACHINE_TAG}\n{render(lines)}")
            report.written.append(path.name)
        except (TarabError, OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("Transcribing %s failed: %s", path.name, exc)
            report.failed[path.name] = str(exc)
