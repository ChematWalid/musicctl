"""Probable duplicate audio files (same artist and title under different names)."""

from __future__ import annotations

import re
from collections import defaultdict

from ..app import App
from ..core.naming import AUDIO_EXTENSIONS, normalize_key
from .base import CHECKS, Finding, NoFix

_NOISE = re.compile(
    r"\s*[\(\[](official|audio|lyrics?|video|hq|hd|remaster(ed)?|\d+)[^\)\]]*[\)\]]", re.IGNORECASE
)


def duplicate_key(stem: str) -> str:
    """Normalised `Artist - Title` without noise like "(Official Audio)" or "(1)"."""
    return normalize_key(_NOISE.sub("", stem))


class DuplicatesCheck(NoFix):
    """Groups files whose cleaned names collide (report only: choosing the keeper is yours)."""

    name = "duplicates"
    description = "Probable duplicate audio files"

    def run(self, app: App) -> list[Finding]:
        """One finding per group of probable duplicates."""
        groups: dict[str, list[str]] = defaultdict(list)
        tracks = app.cfg.tracks_dir
        for path in tracks.iterdir() if tracks.is_dir() else []:
            if path.suffix.lower() in AUDIO_EXTENSIONS:
                groups[duplicate_key(path.stem)].append(path.name)
        return [
            Finding(self.name, "warning", "probable duplicates: " + " | ".join(sorted(names)))
            for names in groups.values()
            if len(names) > 1
        ]


CHECKS.register("duplicates", DuplicatesCheck())
