"""Print YouTube Music radio tracks for seed songs as JSON. Usage: ytm_radio.py '["Artist - Title", ...]'"""

import json
import sys

from ytmusicapi import YTMusic

seeds = json.loads(sys.argv[1])
ytm = YTMusic()
results = []

for seed in seeds:
    try:
        found = ytm.search(seed, filter="songs", limit=1) or ytm.search(seed, filter="videos", limit=1)
        video_id = found[0].get("videoId") if found else None
        if not video_id:
            continue
        for track in ytm.get_watch_playlist(videoId=video_id, limit=25).get("tracks", []):
            tvid = track.get("videoId")
            title = track.get("title") or ""
            artists = ", ".join(a.get("name", "") for a in (track.get("artists") or []) if a.get("name"))
            if tvid and title and artists:
                results.append(
                    {
                        "artist": artists,
                        "title": title,
                        "video_id": tvid,
                        "url": f"https://music.youtube.com/watch?v={tvid}",
                        "seed": seed,
                    }
                )
    except Exception as exc:  # noqa: BLE001 - one bad seed must not abort the others; reported on stderr
        print(f"seed {seed!r} failed: {exc}", file=sys.stderr)

print(json.dumps(results, ensure_ascii=False))
