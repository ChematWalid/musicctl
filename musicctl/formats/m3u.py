"""Extended M3U / M3U8 (`#EXTM3U` + `#EXTINF:<seconds>,<label>`), also the store's canonical format."""

from __future__ import annotations

from pathlib import Path

from ..core.models import PlaylistEntry
from ..platform.reading import read_if_there
from .base import FORMATS, TrackRef

HEADER = "#EXTM3U"
EXTINF = "#EXTINF:"


def _parse_extinf(meta: str) -> tuple[int, str]:
    if "," not in meta:
        return 0, ""
    dur_part, label = meta.split(",", 1)
    try:
        return max(0, int(float(dur_part.strip()))), label.strip()
    except (ValueError, OverflowError):
        return 0, label.strip()


class M3UCodec:
    """Extended M3U; `.m3u8` is the same format, UTF-8 by definition."""

    name = "m3u8"
    extensions: tuple[str, ...] = (".m3u8", ".m3u")
    description = "Extended M3U (VLC, mpv, MPD, Audacious, cmus, phones...)"

    def read(self, path: Path) -> list[PlaylistEntry]:
        """Store entries of an M3U file; a missing file yields an empty list."""
        return self.loads(read_if_there(path) or "")

    def loads(self, text: str) -> list[PlaylistEntry]:
        """
        Parse extended M3U text into store entries, tolerating plain M3U lines.

        Not with `splitlines`, which also splits at U+2028 inside of names.
        """
        entries: list[PlaylistEntry] = []
        duration, label = 0, ""
        for line in text.split("\n"):
            s = line.strip()
            if not s or s.startswith(HEADER):
                continue
            if s.startswith(EXTINF):
                duration, label = _parse_extinf(s[len(EXTINF) :])
                continue
            if s.startswith("#"):
                continue
            entries.append(PlaylistEntry(duration=duration, label=label or Path(s).stem, path_str=s))
            duration, label = 0, ""
        return entries

    def dumps(self, entries: list[PlaylistEntry]) -> str:
        """
        Serialise store entries with a trailing newline.

        A path that begins with "#" would be read as a comment.
        """
        lines = [HEADER]
        for e in entries:
            path = f"./{e.path_str}" if e.path_str.startswith("#") else e.path_str
            lines += [f"{EXTINF}{e.duration},{' '.join(e.label.split())}", path]
        return "\n".join(lines) + "\n"

    def parse(self, text: str) -> list[TrackRef]:
        """Interchange view of M3U text."""
        return [TrackRef.from_label(e.label, e.path_str, e.duration) for e in self.loads(text)]

    def render(self, title: str, tracks: list[TrackRef]) -> str:
        """M3U text for interchange tracks (`title` is not representable in M3U)."""
        return self.dumps([PlaylistEntry(t.duration, t.label, t.location) for t in tracks])


M3U = M3UCodec()
FORMATS.register("m3u8", M3U)
