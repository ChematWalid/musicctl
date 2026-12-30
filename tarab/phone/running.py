"""The server for the phone as long as it runs: it begins anew when the config or the password changed."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from ..app import open_app
from ..core import secrets
from ..core.config import MusicConfig, load_config
from ..core.lock import library_lock
from ..core.signals import on_stop
from ..errors import SettingError, TarabError
from ..services import phone
from ..services.timers import PHONE_LOCK
from .api import Api
from .library import Library
from .login import Login
from .transport import PhoneServer

log = logging.getLogger("tarab")

LOOK_SECONDS = 2.0
"""How often it looks whether the config or the password changed."""
TAKE_OVER_SECONDS = 2.0
SEEN_SECONDS = 60.0
"""How often it is noted at most that the same app was here."""
LONGEST_NAME = 40

type Stamp = tuple[int, ...]


class Seen:
    """Notes which app was here last, not at each of its requests."""

    def __init__(self, cfg: MusicConfig) -> None:
        self._cfg = cfg
        self._app = ""
        self._noted = -math.inf

    def __call__(self, app: str) -> None:
        """`app` is what it calls itself. A full disk must not keep the phone out."""
        name = "".join(c for c in app[:LONGEST_NAME] if c.isprintable())
        now = time.monotonic()
        if name == self._app and now - self._noted < SEEN_SECONDS:
            return
        self._app, self._noted = name, now
        try:
            phone.note_seen(self._cfg, name)
        except OSError as exc:
            log.warning("phone: cannot note the last visit: %s", type(exc).__name__)


def _stamp(config: Path | None) -> Stamp:
    paths = [path for path in (config, Path(secrets.SECRETS_PATH).expanduser()) if path]
    return tuple(path.stat().st_mtime_ns if path.is_file() else 0 for path in paths)


@contextmanager
def _server(cfg: MusicConfig) -> Iterator[None]:
    """Answers inside the block. Raises `SettingError` when the port is taken."""
    chosen = phone.settings(cfg)
    api = Api(
        Login(chosen.user, phone.password(cfg), phone.BEFORE.get(chosen.user, "")),
        Library(open_app(cfg)),
        seen=Seen(cfg),
    )
    try:
        server = PhoneServer(api, chosen.host, chosen.port)
    except OSError as exc:
        raise SettingError(
            "phone.port", f"is {chosen.port}, which cannot be used ({exc.strerror}): choose another one."
        ) from exc
    with server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        log.info("Answering the phone at %s", ", ".join(phone.addresses(chosen)))
        try:
            yield
        finally:
            server.shutdown()


def _newer(cfg: MusicConfig, stopped: threading.Event) -> MusicConfig:
    """
    Waits for a change of the config or the password, and returns the config then; `cfg` when `stopped`.

    A config that cannot be used, as in the middle of an edit, is told once and waits for the next change.
    """
    before = _stamp(cfg.path)
    while not stopped.wait(LOOK_SECONDS):
        now = _stamp(cfg.path)
        if now == before:
            continue
        before = now
        try:
            changed = load_config(cfg.path, must_exist=False)
            phone.settings(changed)
            phone.password(changed)
        except (TarabError, OSError, ValueError) as exc:
            log.warning("phone: the old settings stay in use: %s", exc)
            continue
        return changed
    return cfg


def serve(cfg: MusicConfig, wait: bool = False, ready: Callable[[], object] = lambda: None) -> None:
    """
    Answer the phone until SIGTERM or Ctrl+C.

    Args:
        wait: While another one is running, wait for its end.
        ready: Called each time it begins to answer.

    Raises:
        LibraryBusyError: If another one is running, unless it waits.
        TarabError: If the settings or the port cannot be used.
    """
    stopped = threading.Event()
    timeout, poll = (math.inf, TAKE_OVER_SECONDS) if wait else (0.0, 0.0)
    with library_lock(cfg.state_dir, timeout=timeout, poll=poll, filename=PHONE_LOCK), on_stop(stopped.set):
        while not stopped.is_set():
            with _server(cfg):
                ready()
                cfg = _newer(cfg, stopped)
