"""Persistent `sync.log` (rotated at 5 MiB) so unattended timer runs can be inspected later."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FILENAME = "sync.log"
MAX_BYTES = 5 * 1024 * 1024


def attach_sync_log(state_dir: Path) -> logging.Handler:
    """Add a DEBUG-level rotating file handler for the `musicctl` logger and return it."""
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
    return handler
