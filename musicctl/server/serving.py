"""Running the server until it is told to stop, and telling clients where it is."""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import threading
from contextlib import suppress
from pathlib import Path

from ..core.config import MusicConfig
from ..core.lock import LibraryBusyError, library_lock
from ..core.signals import on_stop
from ..errors import BrokenConfigError, MusicctlError, UnreadableError
from ..history.cliamp import CLIAMP
from ..platform.files import remove, replace
from ..platform.reading import read_text
from .service import STOP_SECONDS, Service
from .transport import RpcServer

log = logging.getLogger("musicctl")


STATE_FILENAME = "serve.json"
KEEP_SECONDS = 120.0
"""How often the plays of cliamp are copied: it has each song once, so one on repeat replaces itself."""


def write_state(path: Path, server: RpcServer) -> None:
    """Tell clients of this user the address and token; the file is never readable by others."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    remove(tmp, missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"url": server.url, "token": server.token}, f)
    replace(tmp, path)


def _keep_plays(cfg: MusicConfig, stopped: threading.Event) -> None:
    """A config that cannot be read now may be readable the next time."""
    while True:
        try:
            CLIAMP.keep(cfg)
        except UnreadableError as exc:
            log.warning("%s", exc)
        if stopped.wait(KEEP_SECONDS):
            return


def _existing(config: Path | None) -> Path | None:
    """The config file, or None for a new user: the guide in the window makes it."""
    return config if config is not None and config.is_file() else None


def serve(cfg: MusicConfig, host: str, port: int, dry_run: bool = False, with_stdin: bool = False) -> None:
    """
    Answer requests until SIGTERM or Ctrl+C, or `with_stdin` until the input closes.

    No request may wait for the terminal that the server was started from. A wrong config ends it here, before
    it listens; one that cannot be read at all does not, so that a client can ask for the last good one.

    Raises:
        MusicctlError: If the address cannot be used.
    """
    service = Service(_existing(cfg.path), dry_run)
    try:
        server = RpcServer(service, host, port)
    except (OSError, OverflowError) as exc:
        raise MusicctlError(f"Cannot listen on {host}:{port}: {exc}") from exc
    if not _is_loopback(host):
        log.warning("Listening on %s: requests and the token cross the network unencrypted.", host)
    starter = os.dup(0) if with_stdin else None
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    path = cfg.state_dir / STATE_FILENAME
    stopped = threading.Event()
    with server, on_stop(lambda: threading.Thread(target=server.shutdown).start()):
        if starter is not None:
            threading.Thread(target=_stop_with, args=(starter, server), daemon=True).start()
        with suppress(BrokenConfigError):
            service.app()
        write_state(path, server)
        service.load()
        if not dry_run:
            threading.Thread(target=_keep_plays, args=(cfg, stopped), daemon=True).start()
        log.info("Serving %s (address and token: %s)", server.url, path)
        try:
            server.serve_forever()
        finally:
            stopped.set()
            _forget_state(path, server)
            service.close()
            _wait_for_changes(cfg)


def _wait_for_changes(cfg: MusicConfig) -> None:
    """Let a request that is changing the library finish."""
    try:
        with library_lock(cfg.state_dir, timeout=STOP_SECONDS):
            pass
    except LibraryBusyError as exc:
        log.warning("%s", exc)


def _stop_with(starter: int, server: RpcServer) -> None:
    """Stop `server` when the other end of the pipe `starter` closes, as it does when its program is killed."""
    while os.read(starter, 1024):
        pass
    server.shutdown()


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _forget_state(path: Path, server: RpcServer) -> None:
    """Remove the state file unless a newer server wrote it."""
    try:
        if json.loads(read_text(path)).get("token") == server.token:
            remove(path)
    except (OSError, UnreadableError, ValueError) as exc:
        log.warning("Could not remove %s: %s", path, exc)
