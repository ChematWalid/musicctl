"""
Run spotDL with progress hooks: prints `__PCT__:<percent>:<stage>` lines for musicctl's bar.

Usage: spotdl_progress.py <spotdl arguments...>
"""

import sys

from spotdl.console import console_entry_point
from spotdl.download.progress_handler import SongTracker

_original_hook = SongTracker.yt_dlp_progress_hook
_original_update = SongTracker.update


def _hook(self, data):
    if data.get("status") == "downloading":
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        done = data.get("downloaded_bytes")
        if total and done:
            print(
                f"__PCT__:{20.0 + done / total * 60.0:.1f}:Downloading ({done * 100 / total:.0f}%)",
                flush=True,
            )
    return _original_hook(self, data)


def _update(self, message=""):
    text = str(message)
    if "Searching" in text:
        print("__PCT__:10.0:Searching audio", flush=True)
    elif "audio meta" in text:
        print("__PCT__:18.0:Fetching metadata", flush=True)
    elif "Embedding" in text:
        print("__PCT__:88.0:Embedding tags & lyrics", flush=True)
    elif text in ("Done", "Skipped"):
        print(f"__PCT__:100.0:{text}", flush=True)
    return _original_update(self, message)


SongTracker.yt_dlp_progress_hook = _hook
SongTracker.update = _update
sys.argv = ["spotdl", *sys.argv[1:]]
console_entry_point()
