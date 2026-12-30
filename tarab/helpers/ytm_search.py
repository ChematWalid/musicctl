"""
Search YouTube Music for songs, without a login.

Usage: ytm_search.py FILE
FILE (JSON): a list of texts.
Prints: for each text a list of up to 10 results: {"id", "title", "artists", "seconds" (or null), "album" (or null)}
"""

import json
import sys

from ytmusicapi import YTMusic

RESULTS = 10


def result(song):
    """The fields that musicctl compares."""
    return {
        "id": song["videoId"],
        "title": song.get("title") or "",
        "artists": [a["name"] for a in song.get("artists") or [] if a.get("name")],
        "seconds": song.get("duration_seconds"),
        "album": (song.get("album") or {}).get("name"),
    }


with open(sys.argv[1], encoding="utf-8") as f:
    texts = json.load(f)
ytm = YTMusic()
found = []
for i, text in enumerate(texts, start=1):
    songs = ytm.search(text, filter="songs", limit=RESULTS)
    found.append([result(s) for s in songs if s.get("videoId") and s.get("isAvailable", True)][:RESULTS])
    print(f"__PROGRESS__ {i} {len(texts)} Searched {text}", file=sys.stderr, flush=True)
print(json.dumps(found, ensure_ascii=False))
