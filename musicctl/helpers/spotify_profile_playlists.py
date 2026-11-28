"""Print the public playlists of a Spotify user as JSON: [{"name", "url"}]. Usage: spotify_profile_playlists.py USER_ID"""

import json
import sys

from spotapi import PublicPlaylist

user_id = sys.argv[1]
base = PublicPlaylist("37i9dQZF1DXcBWIGoYBM5M").base
base.get_session()
response = base.client.get(
    f"https://spclient.wg.spotify.com/user-profile-view/v3/profile/{user_id}?playlist_limit=200",
    headers={"Authorization": f"Bearer {base.access_token}", "App-Platform": "WebPlayer"},
)
playlists = response.response.get("public_playlists", [])
print(
    json.dumps(
        [
            {"name": p.get("name"), "url": "https://open.spotify.com/playlist/" + p["uri"].split(":")[-1]}
            for p in playlists
            if "uri" in p
        ]
    )
)
