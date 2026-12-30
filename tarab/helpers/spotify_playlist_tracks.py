"""
Print every track of public Spotify playlists as spotDL-style JSON. Usage: spotify_playlist_tracks.py '["url", ...]'

A file of the user is `spotify:local:ARTIST:ALBUM:TITLE:SECONDS`, and passed on without a link. A row with
only `list_name` marks a playlist without songs to mirror.
"""

import json
import re
import sys
from urllib.parse import unquote_plus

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
    pos = linked = 0
    for page in playlist.paginate_playlist():
        for item in page.get("items", []):
            data = (item.get("itemV2") or {}).get("data") or {}
            uri = data.get("uri") or ""
            own = (
                [unquote_plus(part) for part in uri.split(":")[2:]]
                if uri.startswith("spotify:local:")
                else []
            )
            if not own and (data.get("__typename") != "Track" or not uri.startswith("spotify:track:")):
                continue
            pos += 1
            linked += not own
            sid = "" if own else uri.split(":")[-1]
            artists = [
                a.get("profile", {}).get("name")
                for a in (data.get("artists") or {}).get("items", [])
                if a.get("profile", {}).get("name")
            ] or [(own and own[0]) or "Unknown"]
            dur_ms = (data.get("trackDuration") or {}).get("totalMilliseconds") or 0
            out.append(
                {
                    "song_id": sid,
                    "url": f"https://open.spotify.com/track/{sid}" if sid else "",
                    "name": data.get("name") or (own[2] if len(own) > 2 else "") or "Unknown",
                    "artists": artists,
                    "artist": artists[0],
                    "duration": int(dur_ms // 1000),
                    "list_name": name,
                    "list_url": url,
                    "list_position": pos,
                }
            )
    if not linked:
        out.append({"list_name": name})
print(json.dumps(out, ensure_ascii=False))
