"""CSV: imports Exportify, TuneMyMusic, Soundiiz and generic sheets; exports a generic sheet."""

from __future__ import annotations

import csv
import io

from .base import FORMATS, TrackRef

SEPARATORS = ",;\t"
"""Spreadsheets write a semicolon where numbers have a comma."""

TITLE_COLUMNS = ("title", "track name", "track", "name", "song")
ARTIST_COLUMNS = ("artist", "artist name(s)", "artist name", "artists", "creator")
ALBUM_COLUMNS = ("album", "album name")
LOCATION_COLUMNS = ("path", "location", "file", "url", "track uri", "uri", "spotify - id")
DURATION_MS_COLUMNS = ("duration (ms)", "duration_ms")
DURATION_S_COLUMNS = ("duration", "length", "duration (s)")


def read_rows(text: str) -> csv.DictReader[str]:
    """The rows by the names in the first line, which also tells what separates them."""
    header = text.lstrip("\ufeff\r\n").partition("\n")[0]
    return csv.DictReader(
        io.StringIO(text.lstrip("\ufeff"), newline=""), delimiter=max(SEPARATORS, key=header.count)
    )


def _pick(row: dict[str, str], names: tuple[str, ...]) -> str:
    for name in names:
        value = row.get(name, "").strip()
        if value:
            return value
    return ""


def _duration(row: dict[str, str]) -> int:
    ms = _pick(row, DURATION_MS_COLUMNS)
    if ms.replace(".", "", 1).isdigit():
        return int(float(ms)) // 1000
    secs = _pick(row, DURATION_S_COLUMNS)
    return int(float(secs)) if secs.replace(".", "", 1).isdigit() else 0


def _location(row: dict[str, str]) -> str:
    value = _pick(row, LOCATION_COLUMNS)
    if value.startswith("spotify:track:"):
        return "https://open.spotify.com/track/" + value.rsplit(":", 1)[-1]
    return value


class CSVFormat:
    """Header-driven CSV; column names are matched case-insensitively."""

    name = "csv"
    extensions: tuple[str, ...] = (".csv",)
    description = "CSV (Exportify, TuneMyMusic, Soundiiz, spreadsheets)"

    def parse(self, text: str) -> list[TrackRef]:
        """One track per row that has a title, artist or location."""
        tracks = []
        for raw in read_rows(text):
            row = {str(k).strip().lower(): (v or "") for k, v in raw.items() if k is not None}
            ref = TrackRef(
                location=_location(row),
                title=_pick(row, TITLE_COLUMNS),
                artist=_pick(row, ARTIST_COLUMNS).replace(";", ", "),
                album=_pick(row, ALBUM_COLUMNS),
                duration=_duration(row),
            )
            if ref.location or ref.title or ref.artist:
                tracks.append(ref)
        return tracks

    def render(self, title: str, tracks: list[TrackRef]) -> str:
        """`title,artist,album,duration,path` rows."""
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["title", "artist", "album", "duration", "path"])
        for t in tracks:
            writer.writerow([t.title or t.label, t.artist, t.album, t.duration, t.location])
        return out.getvalue()


FORMATS.register("csv", CSVFormat())
