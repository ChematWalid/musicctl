"""Extended M3U / M3U8 (`#EXTM3U` + `#EXTINF:<seconds>,<label>`)."""

from __future__ import annotations

from pathlib import Path

from ..core.models import PlaylistEntry
from .base import CODECS

HEADER = "#EXTM3U"
EXTINF = "#EXTINF:"


class M3UCodec:
    """Extended M3U codec; `.m3u8` is the same format, UTF-8 by definition."""

    name = "m3u8"
    extensions: tuple[str, ...] = (".m3u8", ".m3u")

    def read(self, path: Path) -> list[PlaylistEntry]:
        """Parse an extended M3U file; missing files yield an empty list."""
        if not path.is_file():
            return []
        return self.loads(path.read_text(encoding="utf-8"))

    def loads(self, text: str) -> list[PlaylistEntry]:
        """Parse extended M3U text into entries, tolerating plain M3U lines."""
        entries: list[PlaylistEntry] = []
        pending_dur = 0
        pending_label = ""
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith(HEADER):
                continue
            if s.startswith(EXTINF):
                meta = s[len(EXTINF) :]
                if "," in meta:
                    dur_part, label_part = meta.split(",", 1)
                    try:
                        pending_dur = int(float(dur_part.strip()))
                    except ValueError:
                        pending_dur = 0
                    pending_label = label_part.strip()
                continue
            if s.startswith("#"):
                continue
            entries.append(
                PlaylistEntry(duration=pending_dur, label=pending_label or Path(s).stem, path_str=s)
            )
            pending_dur = 0
            pending_label = ""
        return entries

    def dumps(self, entries: list[PlaylistEntry]) -> str:
        """Serialise entries as extended M3U with a trailing newline."""
        lines = [HEADER]
        for e in entries:
            lines.append(f"{EXTINF}{e.duration},{e.label}")
            lines.append(e.path_str)
        return "\n".join(lines) + "\n"


M3U = CODECS.register("m3u8", M3UCodec())
