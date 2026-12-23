"""
Create a YouTube Music playlist, or replace the songs of one.

Usage: ytm_push.py AUTH_FILE PAYLOAD_FILE
PAYLOAD_FILE (JSON): {"name", "playlist_id" (or null), "privacy", "video_ids"}
Prints: {"playlist_id", "refused": [ids that YouTube does not take],
         "remote": the playlist as read back (see ytm_read.py), or null}
The old songs go only after the new ones are there: broken off, the playlist has too many, never none.
"""

import json
import re
import sys
import time

from ytm_read import read_playlist
from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicServerError

AT_ONCE = 100
NOT_THERE = re.compile(r"HTTP (400|404)\b")
READS = 3
READ_SECONDS = 2  # until YouTube shows what was added

ytm = YTMusic(sys.argv[1])
with open(sys.argv[2], encoding="utf-8") as f:
    payload = json.load(f)
wanted = payload["video_ids"]


def report(done, detail):
    print(f"__PROGRESS__ {done} {len(wanted) + 1} {detail}", file=sys.stderr, flush=True)


def accepted(playlist_id, ids):
    """Whether YouTube added all of `ids`. Raises for what has nothing to do with them, such as an ended login."""
    try:
        answer = ytm.add_playlist_items(playlist_id, ids, duplicates=True)
    except YTMusicServerError as exc:
        if not NOT_THERE.search(str(exc)):
            raise
        return False
    return "SUCCEEDED" in str(answer.get("status") if isinstance(answer, dict) else answer)


def add(playlist_id):
    """Add all that YouTube takes; returns the others."""
    refused = []
    for start in range(0, len(wanted), AT_ONCE):
        ids = wanted[start : start + AT_ONCE]
        if not accepted(playlist_id, ids):  # one that is gone spoils them all
            refused += [v for v in ids if not accepted(playlist_id, [v])]
        report(start + len(ids), "Songs added")
    if wanted and len(refused) == len(wanted):
        sys.exit("YouTube takes none of the songs; the playlist stays as it was")
    return refused


def create():
    created = ytm.create_playlist(payload["name"], "Synced by musicctl", payload["privacy"])
    if not isinstance(created, str):
        sys.exit(f"create_playlist failed: {created}")
    try:
        return created, add(created)
    except BaseException:
        ytm.delete_playlist(created)  # else every new try leaves one more
        raise


def replace(playlist_id, old):
    refused = add(playlist_id)
    if old:
        answer = ytm.remove_playlist_items(playlist_id, old)
        if "SUCCEEDED" not in str(answer):
            sys.exit(f"the old songs could not be removed: {answer}")
    return refused


def read_back(playlist_id, songs):
    """The playlist, once it shows as many songs as it should have, or as it is after some time."""
    for attempt in range(READS):
        if attempt:
            time.sleep(READ_SECONDS)
        remote = read_playlist(ytm, playlist_id)
        if len(remote["tracks"]) == songs:
            break
    return remote


playlist_id = payload["playlist_id"]
current = []
if playlist_id:
    try:
        current = ytm.get_playlist(playlist_id, limit=None).get("tracks") or []
    except (KeyError, YTMusicServerError) as exc:  # KeyError: an empty answer, for one that was deleted
        if isinstance(exc, YTMusicServerError) and not NOT_THERE.search(str(exc)):
            raise
        print(f"playlist {playlist_id} unavailable ({exc}); creating a new one", file=sys.stderr)
        playlist_id = None
if playlist_id:
    refused = replace(playlist_id, [t for t in current if t.get("setVideoId")])
else:
    playlist_id, refused = create()
report(len(wanted) + 1, "Playlist updated")
try:
    remote = read_back(playlist_id, len(wanted) - len(refused))
except Exception as exc:  # noqa: BLE001 - the push itself succeeded; reported on stderr
    print(
        f"could not read the playlist back ({type(exc).__name__}); pull cannot see removals", file=sys.stderr
    )
    remote = None
print(json.dumps({"playlist_id": playlist_id, "refused": refused, "remote": remote}))
