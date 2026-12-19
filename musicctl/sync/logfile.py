"""Persistent `sync.log` (rotated at 5 MiB) so unattended timer runs can be inspected later."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILENAME = "sync.log"
MAX_BYTES = 5 * 1024 * 1024


@contextmanager
def sync_log(state_dir: Path) -> Iterator[None]:
    """Also write the messages of the `musicctl` logger, from DEBUG up, to a rotating file."""
    state_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        state_dir / LOG_FILENAME, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8"
    )
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    logger = logging.getLogger("musicctl")
    logger.addHandler(handler)
    if logger.level == logging.NOTSET or logger.level > logging.DEBUG:
        logger.setLevel(logging.DEBUG)
        for existing in logging.getLogger().handlers:
            if existing.level == logging.NOTSET:
                existing.setLevel(logging.getLogger().level)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        handler.close()
