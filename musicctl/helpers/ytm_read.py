"""
Read one YouTube Music playlist completely.

Usage: ytm_read.py AUTH_FILE_OR_EMPTY PLAYLIST_ID_OR_EMPTY NAME
Without an id, NAME is looked up among your own playlists (needs AUTH_FILE).
Prints: {"id", "counted" (else `hidden` is a guess), "hidden", "tracks": [{"id" (may be ""), "title", "artists", "duration", "available", "entry"}]}

ytmusicapi raises `KeyError` for an empty answer.
"""

import json
import sys

from ytmusicapi import YTMusic


def read_playlist(ytm, playlist_id):
    """
    The playlist as printed; `hidden` tracks are counted by YouTube but not listed (deleted, private).

    ytmusicapi stops silently when a page is lost; hidden tracks give the same answer twice.
    """

    def read():
        playlist = ytm.get_playlist(playlist_id, limit=None)
        tracks = [
            {
                "id": t.get("videoId") or "",
                "title": t.get("title") or "",
                "artists": [a["name"] for a in t.get("artists") or [] if a.get("name")],
                "duration": int(t.get("duration_seconds") or 0),
                "available": t.get("isAvailable", True),
                "entry": t.get("setVideoId"),
            }
            for t in playlist.get("tracks") or []
        ]
        return playlist.get("trackCount"), tracks

    count, tracks = read()
    if count is None or len(tracks) < count:
        if read() != (count, tracks):
            raise RuntimeError(f"YouTube sent only part of the playlist ({len(tracks)} of {count} songs)")
    hidden = 1 if count is None else max(0, count - len(tracks))
    return {"id": playlist_id, "counted": count is not None, "hidden": hidden, "tracks": tracks}


def own_playlist(ytm, name):
    """Id of your playlist titled `name`."""
    found = [
        p["playlistId"]
        for p in ytm.get_library_playlists(limit=None)
        if p.get("owned", True) and str(p.get("title")).casefold() == name.casefold()
    ]
    if len(found) != 1:
        sys.exit(f"{len(found) or 'none'} of your YouTube Music playlists is called '{name}'")
    return found[0]


if __name__ == "__main__":
    auth_file, wanted_id, wanted_name = sys.argv[1:]
    client = YTMusic(auth_file) if auth_file else YTMusic()
    wanted_id = wanted_id or own_playlist(client, wanted_name)
    try:
        result = read_playlist(client, wanted_id)
    except KeyError:
        sys.exit(f"playlist {wanted_id} does not exist or is not visible to this account")
    print(json.dumps(result, ensure_ascii=False))
