"""
Print YouTube Music suggestions for seeds as JSON, alternating between the seeds.

Usage: ytm_radio.py '[{"kind": "song" | "artist" | "theme", "text": "..."}, ...]'
"""

import json
import random
import sys
from itertools import chain, zip_longest

from ytmusicapi import YTMusic

ytm = None
"""Made for the first seed, since that asks YouTube Music already."""


def song_radio(text):
    """Radio of the best search match."""
    found = ytm.search(text, filter="songs", limit=1) or ytm.search(text, filter="videos", limit=1)
    video_id = found[0].get("videoId") if found else None
    return ytm.get_watch_playlist(videoId=video_id, limit=25).get("tracks", []) if video_id else []


def artist_radio(text):
    """Radio of the artist: their songs and similar artists."""
    found = ytm.search(text, filter="artists", limit=1)
    radio = found[0].get("radioId") if found else None
    return ytm.get_watch_playlist(playlistId=radio, limit=50).get("tracks", []) if radio else song_radio(text)


def theme_tracks(text):
    """Shuffled tracks of the best editorial and community playlists for a genre, mood or theme."""
    tracks = []
    for kind in ("featured_playlists", "community_playlists"):
        for playlist in ytm.search(text, filter=kind, limit=2)[:2]:
            if playlist.get("browseId"):
                tracks += ytm.get_playlist(playlist["browseId"], limit=100).get("tracks", [])
    random.shuffle(tracks)
    return tracks


def seconds(track):
    """Length of a track, which is given as a number or as "3:45"."""
    if track.get("duration_seconds"):
        return track["duration_seconds"]
    parts = (track.get("length") or track.get("duration") or "").split(":")
    if not all(part.isdecimal() for part in parts):
        return None
    return sum(int(part) * 60**i for i, part in enumerate(reversed(parts)))


def to_item(track, seed):
    """The fields musicctl needs, or None for unavailable tracks. Rather the song than a video of it."""
    other = track.get("counterpart") or {}
    if other.get("videoType") == "MUSIC_VIDEO_TYPE_ATV":
        track = other
    video_id = track.get("videoId")
    title = track.get("title") or ""
    artists = ", ".join(a.get("name", "") for a in (track.get("artists") or []) if a.get("name"))
    if not (video_id and title and artists):
        return None
    url = f"https://music.youtube.com/watch?v={video_id}"
    pictures = track.get("thumbnails") or track.get("thumbnail") or []
    return {
        "artist": artists,
        "title": title,
        "video_id": video_id,
        "url": url,
        "seed": seed,
        "duration": seconds(track),
        "album": (track.get("album") or {}).get("name"),
        "thumbnail": pictures[-1].get("url") if pictures else None,
    }


FETCH = {"song": song_radio, "artist": artist_radio, "theme": theme_tracks}
per_seed = []
error = ""
for seed in json.loads(sys.argv[1]):
    try:
        ytm = ytm or YTMusic()
        items = (to_item(t, seed["text"]) for t in FETCH[seed["kind"]](seed["text"]))
        per_seed.append([i for i in items if i])
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
        print(f"seed {seed['text']!r} failed: {error}", file=sys.stderr)

if error and not per_seed:
    sys.exit(f"YouTube Music does not answer: {error}")

print(json.dumps([i for i in chain.from_iterable(zip_longest(*per_seed)) if i], ensure_ascii=False))
