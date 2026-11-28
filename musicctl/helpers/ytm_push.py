"""
Create or replace a YouTube Music playlist.

Usage: ytm_push.py AUTH_FILE PAYLOAD_JSON
PAYLOAD: {"name", "playlist_id" (or null), "privacy", "tracks": [{"label", "video_id" (or null)}]}
Prints: {"playlist_id", "video_ids": [resolved id or null per track]}
"""

import json
import sys

from ytmusicapi import YTMusic

ytm = YTMusic(sys.argv[1])
payload = json.loads(sys.argv[2])


def search(label):
    found = ytm.search(label, filter="songs", limit=1)
    return found[0].get("videoId") if found else None


video_ids = [t.get("video_id") or search(t["label"]) for t in payload["tracks"]]
wanted = [v for v in video_ids if v]
playlist_id = payload.get("playlist_id")
current = None
if playlist_id:
    try:
        current = ytm.get_playlist(playlist_id, limit=None).get("tracks") or []
    except Exception as exc:  # noqa: BLE001 - deleted on YouTube Music: recreate it below
        print(f"playlist {playlist_id} unavailable ({exc}); creating a new one", file=sys.stderr)
        playlist_id = None
if playlist_id:
    removable = [t for t in current if t.get("setVideoId")]
    if removable:
        ytm.remove_playlist_items(playlist_id, removable)
    if wanted:
        ytm.add_playlist_items(playlist_id, wanted, duplicates=True)
else:
    playlist_id = ytm.create_playlist(
        payload["name"], "Synced by musicctl", payload.get("privacy", "PRIVATE"), wanted
    )
    if not isinstance(playlist_id, str):
        sys.exit(f"create_playlist failed: {playlist_id}")
print(json.dumps({"playlist_id": playlist_id, "video_ids": video_ids}))
