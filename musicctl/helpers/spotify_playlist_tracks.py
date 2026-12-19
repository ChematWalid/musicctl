"""Print every track of public Spotify playlists as spotDL-style JSON. Usage: spotify_playlist_tracks.py '["url", ...]'"""

import json
import re
import sys

from spotapi import PublicPlaylist

out = []
for url in json.loads(sys.argv[1]):
    match = re.search(r"playlist/([A-Za-z0-9]+)", url)
    if not match:
        continue
    pid = match.group(1)
    playlist = PublicPlaylist(pid)
    info = playlist.get_playlist_info()
    name = info.get("data", {}).get("playlistV2", {}).get("name") or info.get("name") or pid
    pos = 0
    for page in playlist.paginate_playlist():
        for item in page.get("items", []):
            data = (item.get("itemV2") or {}).get("data") or {}
            if data.get("__typename") != "Track":
                continue
            uri = data.get("uri") or ""
            if not uri.startswith("spotify:track:"):
                continue
            pos += 1
            sid = uri.split(":")[-1]
            artists = [
                a.get("profile", {}).get("name")
                for a in (data.get("artists") or {}).get("items", [])
                if a.get("profile", {}).get("name")
            ] or ["Unknown"]
            dur_ms = (data.get("trackDuration") or {}).get("totalMilliseconds") or 0
            out.append(
                {
                    "song_id": sid,
                    "url": f"https://open.spotify.com/track/{sid}",
                    "name": data.get("name") or "Unknown",
                    "artists": artists,
                    "artist": artists[0],
                    "duration": int(dur_ms // 1000),
                    "list_name": name,
                    "list_url": url,
                    "list_position": pos,
                }
            )
    if pos == 0:
        out.append({"list_name": name})  # marks an empty playlist
print(json.dumps(out, ensure_ascii=False))
