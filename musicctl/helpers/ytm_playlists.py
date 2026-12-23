"""
Print YouTube Music playlist tracks as spotDL-style JSON.

Usage: ytm_playlists.py AUTH_FILE_OR_EMPTY '["library" | playlist id | playlist URL, ...]'

A song without `song_id` is gone, or a file of the user. A row with only `list_name` marks a playlist without
songs to mirror.
"""

import json
import re
import sys

from ytmusicapi import YTMusic

auth_file, selectors = sys.argv[1], json.loads(sys.argv[2])
ytm = YTMusic(auth_file) if auth_file else YTMusic()


def playlist_ids():
    for selector in selectors:
        if selector == "library":
            for pl in ytm.get_library_playlists(limit=None):
                if pl.get("playlistId") not in (None, "LM", "SE"):
                    yield pl["playlistId"]
            continue
        match = re.search(r"list=([A-Za-z0-9_-]+)", selector)
        yield match.group(1) if match else selector


out = []
for pid in dict.fromkeys(playlist_ids()):
    playlist = ytm.get_playlist(pid, limit=None)
    name = playlist.get("title") or pid
    linked = 0
    for pos, track in enumerate(playlist.get("tracks") or [], start=1):
        vid = track.get("videoId")
        artists = [a["name"] for a in track.get("artists") or [] if a.get("name")]
        if not track.get("title"):
            continue
        linked += bool(vid)
        out.append(
            {
                "song_id": f"ytm:{vid}" if vid else "",
                "url": f"https://music.youtube.com/watch?v={vid}" if vid else "",
                "name": track["title"],
                "artists": artists or ["Unknown"],
                "duration": int(track.get("duration_seconds") or 0),
                "list_name": name,
                "list_url": f"https://music.youtube.com/playlist?list={pid}",
                "list_position": pos,
            }
        )
    if not linked:
        out.append({"list_name": name})
print(json.dumps(out, ensure_ascii=False))
