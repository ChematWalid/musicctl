"""
Print the names of the artists that YouTube Music finds for a text, without a login.

Usage: ytm_artists.py TEXT
"""

import json
import sys

from ytmusicapi import YTMusic

RESULTS = 6

found = YTMusic().search(sys.argv[1], filter="artists", limit=RESULTS)
names = [artist["artist"] for artist in found if artist.get("artist")]
print(json.dumps(list(dict.fromkeys(names))[:RESULTS], ensure_ascii=False))
