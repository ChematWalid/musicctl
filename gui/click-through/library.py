"""Makes a library of silent songs with invented names and covers, and prints its config file.

Usage: python library.py FOLDER
"""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from mutagen.id3 import APIC, ID3, TALB, TCON, TDRC, TIT2, TPE1, TRCK

FRAME = b"\xff\xfb\x90\xc4" + bytes(413)
"""MPEG 1 layer 3, 128 kbit/s, 44.1 kHz: silence for 26 ms."""
FRAMES_PER_SECOND = 44100 / 1152
SECONDS = 180
SIDE = 200
"""Pixels of a cover."""

ALBUMS = [
    ("Amber Field", "Slow Rivers", 2019, "Folk", (196, 120, 60)),
    ("Night Signal", "Glass Towers", 2021, "Electronic", (70, 90, 190)),
    ("The Paper Kites Club", "Letters Home", 2016, "Pop", (180, 70, 110)),
    ("مرفأ", "ضوء بعيد", 2023, "Jazz", (60, 140, 120)),
]
TITLES = ["First Light", "Long Way Down", "Harbour", "Seven Windows", "Quiet Engine"]
PLAYLISTS = {"Evening": slice(0, 8), "Running": slice(6, 14)}


def png(colour: tuple[int, int, int]) -> bytes:
    """A square that gets darker towards the bottom."""
    rows = b"".join(
        b"\0" + bytes(part * (2 * SIDE - y) // (2 * SIDE) for part in colour) * SIDE for y in range(SIDE)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", SIDE, SIDE, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def make_songs(folder: Path) -> list[Path]:
    """Every album with every title."""
    songs = []
    for artist, album, year, genre, colour in ALBUMS:
        for number, title in enumerate(TITLES, start=1):
            path = folder / f"{artist} - {title}.mp3"
            path.write_bytes(FRAME * round(SECONDS * FRAMES_PER_SECOND))
            tags = ID3()  # type: ignore[no-untyped-call]
            values = ((TPE1, artist), (TALB, album), (TIT2, title), (TCON, genre), (TDRC, str(year)))
            for kind, value in (*values, (TRCK, f"{number}/{len(TITLES)}")):
                tags.add(kind(encoding=3, text=[value]))  # type: ignore[no-untyped-call]
            tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=png(colour)))  # type: ignore[no-untyped-call]
            tags.save(path)
            songs.append(path)
    return songs


def main(root: Path) -> None:
    """Songs, playlists and a config that keeps everything in `root`. JSON strings are also TOML."""
    folders = {
        f"{name}_dir": root / place
        for name, place in (("tracks", "Tracks"), ("playlists", "Playlists"), ("state", "state"))
    }
    for folder in folders.values():
        folder.mkdir(parents=True)
    config = root / "config.toml"
    paths = "".join(f"{key} = {json.dumps(str(folder))}\n" for key, folder in folders.items())
    config.write_text(f'[paths]\n{paths}[sync]\nlink_mode = "m3u"\n', encoding="utf-8")
    songs = make_songs(folders["tracks_dir"])
    musicctl = [sys.executable, "-m", "musicctl", "-c", str(config), "-q"]
    for name, part in PLAYLISTS.items():
        for song in songs[part]:
            subprocess.run([*musicctl, "add", str(song), "-p", name, "--no-refresh"], check=True)
    print(config)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
