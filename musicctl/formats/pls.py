"""PLS (`[playlist]`, `FileN=`, `TitleN=`, `LengthN=`), used by Winamp, Audacious and internet radio."""

from __future__ import annotations

import re

from .base import FORMATS, TrackRef

_KEY = re.compile(r"^(File|Title|Length)(\d+)$", re.IGNORECASE)


class PLSFormat:
    """PLS version 2."""

    name = "pls"
    extensions: tuple[str, ...] = (".pls",)
    description = "PLS (Winamp, Audacious, radio streams)"

    def parse(self, text: str) -> list[TrackRef]:
        """Tracks ordered by their index number."""
        fields: dict[int, dict[str, str]] = {}
        for line in text.splitlines():
            key, sep, value = line.strip().partition("=")
            match = _KEY.match(key.strip()) if sep else None
            if match:
                fields.setdefault(int(match.group(2)), {})[match.group(1).lower()] = value.strip()
        tracks = []
        for idx in sorted(fields):
            f = fields[idx]
            if not f.get("file"):
                continue
            try:
                duration = max(0, int(f.get("length", "0")))
            except ValueError:
                duration = 0
            ref = (
                TrackRef.from_label(f["title"], f["file"], duration)
                if f.get("title")
                else TrackRef(location=f["file"], duration=duration)
            )
            tracks.append(ref)
        return tracks

    def render(self, title: str, tracks: list[TrackRef]) -> str:
        """PLS text; `title` is not representable in PLS."""
        lines = ["[playlist]"]
        for i, t in enumerate(tracks, start=1):
            lines += [f"File{i}={t.location}", f"Title{i}={t.label}", f"Length{i}={t.duration or -1}"]
        lines += [f"NumberOfEntries={len(tracks)}", "Version=2"]
        return "\n".join(lines) + "\n"


FORMATS.register("pls", PLSFormat())
