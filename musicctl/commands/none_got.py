"""When a sync or pull got none of the songs it tried: then the downloader does not work, not the songs."""

from __future__ import annotations

import logging

from ..ui.output import Output
from ..ui.plural import count

log = logging.getLogger("musicctl")


def tell_none_got(out: Output, tried: int, lost: int) -> None:
    """Say so and let the run count as failed, if all of several songs were `lost`. One alone may be gone."""
    if tried > 1 and lost == tried:
        out.none_got = True
        log.error(
            "None of the %s could be downloaded. There may be no connection, or the programs that download are too old.",
            count(tried, "song"),
            extra={"action": "update_programs"},
        )
