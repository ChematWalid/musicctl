"""Stand-ins for yt-dlp and spotDL: what they find is in a file, and what they were asked is written down."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import executable

SCRIPT = """#!{python}
import json, pathlib, sys
from mutagen.id3 import COMM, ID3, TALB, TIT2, TPE1
here = pathlib.Path({here!r})
name, args = {name!r}, sys.argv[1:]
found = json.loads((here / "found.json").read_text(encoding="utf-8"))
with open(here / "log.txt", "a", encoding="utf-8") as log:
    log.write(json.dumps([name, *args]) + "\\n")

def song(path, artist, title, seconds, video, album=""):
    frame = bytes((0xFF, 0xF3, 0x18, 0xC4)) + bytes(32)  # 36 ms of silence
    path.write_bytes(frame * round(seconds / 0.036))
    tags = ID3()
    tags.add(TPE1(encoding=3, text=[artist]))
    tags.add(TIT2(encoding=3, text=[title]))
    tags.add(TALB(encoding=3, text=[album]))
    tags.add(COMM(encoding=3, lang="eng", desc="", text=["https://www.youtube.com/watch?v=" + video]))
    tags.save(path)

refusals = here / "refusals.txt"
if name == "yt-dlp" and refusals.exists() and (left := int(refusals.read_text(encoding="utf-8"))):
    refusals.write_text(str(left - 1), encoding="utf-8")
    sys.exit("ERROR: [youtube] xyz: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies")
if name in found["broken"]:
    sys.exit(found["why"])
if name == "spotdl" and found["swallowed"]:
    print("AudioProviderError: YT-DLP download error - https://music.youtube.com/watch?v=xyz")
elif name == "spotdl":
    folder, m3u = pathlib.Path.cwd(), pathlib.Path(args[args.index("--m3u") + 1])
    lines = []
    for it in found["spotdl"]:
        path = folder / (it["artist"] + " - " + it["title"] + ".mp3")
        if not path.exists():
            song(path, it["artist"], it["title"], it["seconds"], it["video"], it.get("album", ""))
            path.with_suffix(".lrc").write_text("[00:01.00]la", encoding="utf-8")
        lines.append(path.name)
    m3u.write_text("\\n".join(lines), encoding="utf-8")
elif "--dump-json" in args:
    for it in found["youtube"]:
        print(json.dumps(it))
else:
    folder = next(a for a in args if a.startswith("home:")).removeprefix("home:")
    video = args[-1].rpartition("=")[2]
    it = next(it for it in found["youtube"] if it["id"] == video)
    if it.get("gone"):
        sys.exit("ERROR: [youtube] " + video + ": Video unavailable")
    name = args[args.index("-o") + 1].replace("%(ext)s", "mp3")
    for field, limit, value in (("artist,uploader", 80, it["channel"]), ("title", 140, it["title"])):
        short = value.encode()[:limit].decode(errors="ignore")
        name = name.replace("%(" + field + ")." + str(limit) + "B", short)
    song(pathlib.Path(folder) / name, it.get("artist") or it["channel"], it["title"], it["duration"] or 1, video)
    if any("%(artist|)s" in arg for arg in args):
        print("artist of the video: " + it.get("artist", ""))
    print(pathlib.Path(folder) / name)
"""


class Downloaders:
    """What the two stand-ins find; set `youtube` and `spotdl` before a command."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self._folder = folder
        folder.mkdir()
        for name in ("yt-dlp", "spotdl"):
            script = folder / name
            script.write_text(
                SCRIPT.format(python=sys.executable, here=str(folder), name=name), encoding="utf-8"
            )
            executable(script)
        monkeypatch.setenv("PATH", str(folder))
        monkeypatch.setattr("musicctl.download.spotdl.resolve_spotdl_python", lambda _spotdl: None)
        self.set()

    def set(
        self,
        youtube: list[dict[str, Any]] | None = None,
        spotdl: list[dict[str, Any]] | None = None,
        broken: tuple[str, ...] = (),
        swallowed: bool = False,
        why: str = "no network",
    ) -> None:
        """
        The results of a search on YouTube, the songs that spotDL writes, and the programs that fail and why.

        `swallowed`: spotDL gets no video and, as it does, keeps the reason for itself.
        """
        found = {
            "youtube": youtube or [],
            "spotdl": spotdl or [],
            "broken": broken,
            "swallowed": swallowed,
            "why": why,
        }
        (self._folder / "found.json").write_text(json.dumps(found), encoding="utf-8")

    def refuse(self, times: int) -> None:
        """YouTube takes this computer for a robot the next `times`."""
        (self._folder / "refusals.txt").write_text(str(times), encoding="utf-8")

    def calls(self) -> list[list[str]]:
        """Every call: the program and its arguments."""
        log = self._folder / "log.txt"
        return (
            [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            if log.exists()
            else []
        )

    def downloaded(self) -> list[str]:
        """The addresses that yt-dlp was told to download."""
        return [call[-1] for call in self.calls() if call[0] == "yt-dlp" and "--dump-json" not in call]


def video(ident: str, title: str, channel: str = "somebody", seconds: float | None = 200) -> dict[str, Any]:
    """A result as yt-dlp prints it."""
    return {"id": ident.ljust(11, "0"), "title": title, "channel": channel, "duration": seconds}


def spotify(title: str, artist: str = "Juno Reed", seconds: float = 200, album: str = "") -> dict[str, Any]:
    """A song as spotDL writes it."""
    return {"artist": artist, "title": title, "seconds": seconds, "video": "spotdlvideo", "album": album}
