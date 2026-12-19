"""
Create or replace a YouTube Music playlist.

Usage: ytm_push.py AUTH_FILE PAYLOAD_FILE
PAYLOAD_FILE (JSON): {"name", "playlist_id" (or null), "privacy", "tracks": [{"label", "video_id" (or null)}]}
Prints: {"playlist_id", "video_ids": [resolved id or null per track]}
"""

import json
import sys

from ytmusicapi import YTMusic

ytm = YTMusic(sys.argv[1])
with open(sys.argv[2], encoding="utf-8") as f:
    payload = json.load(f)


def search(label):
    found = ytm.search(label, filter="songs", limit=1)
    return found[0].get("videoId") if found else None


def report(done, total, detail):
    print(f"__PROGRESS__ {done} {total} {detail}", file=sys.stderr, flush=True)


tracks = payload["tracks"]
video_ids = []
for i, track in enumerate(tracks, start=1):
    video_ids.append(track.get("video_id") or search(track["label"]))
    report(i, len(tracks) + 1, f"Matched {track['label']}")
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
report(len(tracks) + 1, len(tracks) + 1, "Playlist updated")
print(json.dumps({"playlist_id": playlist_id, "video_ids": video_ids}))
