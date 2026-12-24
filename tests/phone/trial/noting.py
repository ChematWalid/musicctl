"""A server for the phone with a made-up library, which notes what it was asked: names and parts, never a login."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from musicctl.app import open_app
from musicctl.core.config import MusicConfig, load_config
from musicctl.phone import Api, Library, PhoneServer, transport
from musicctl.phone.answers import Answer
from musicctl.phone.attachment import Attachment
from tests.phone.asking import LOGIN
from tests.phone.trial.nobody import become_nobody

ROOT = Path(__file__).parents[3]
MAKE_LIBRARY = ROOT / "gui/click-through/library.py"
SLOWLY = 3.0
"""Seconds after each part of a song: like a mobile network, so that an app has not loaded all when it jumps."""


@dataclass
class Notes:
    """What was asked, in order."""

    lines: list[str] = field(default_factory=list)
    files: list[tuple[str, int, int, int]] = field(default_factory=list)
    """For each file that was sent to its end: its name, the part (start, stop) and its size."""

    def asked(self, name: str) -> bool:
        return any(line.split()[0] == name for line in self.lines)


class NotingApi(Api):
    """Answers as ever."""

    notes = Notes()

    def answer(self, target: str, address: str) -> Answer | Attachment:
        found = super().answer(target, address)
        name = urlsplit(target).path.rsplit("/", 1)[-1].removesuffix(".view")
        failed = isinstance(found, Answer) and b"failed" in found.body[:300]
        self.notes.lines.append(f"{name} {'refused' if failed else 'answered'}")
        return found


def note_files(notes: Notes) -> None:
    """Notes each part of a file once all of it was sent, and sends songs slowly."""
    parts = Attachment.parts

    def noted(self: Attachment, start: int, stop: int) -> Iterator[bytes]:
        notes.lines.append(f"  {self.path.name} from {start} to {stop} of {self.size}")
        for part in parts(self, start, stop):
            yield part
            if self.kind.startswith("audio/"):
                time.sleep(SLOWLY)
        notes.files.append((self.path.name, start, stop, self.size))

    Attachment.parts = noted  # type: ignore[method-assign]


@contextmanager
def noting_server(folder: Path) -> Iterator[tuple[int, Notes, MusicConfig]]:
    """The port on 127.0.0.1, what is asked there, and the library."""
    become_nobody(folder.with_name("home"))
    subprocess.run([sys.executable, str(MAKE_LIBRARY), str(folder)], check=True, cwd=ROOT)
    notes = NotingApi.notes
    note_files(notes)
    cfg = load_config(folder / "config.toml")
    server = PhoneServer(NotingApi(LOGIN, Library(open_app(cfg))))
    assert server.server_address[0] == transport.THIS_COMPUTER
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port, notes, cfg
    finally:
        server.shutdown()
        server.server_close()
