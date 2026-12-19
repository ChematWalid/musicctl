"""
Spotify login in two steps, with the app credentials and token file of spotDL.

Usage: spotify_auth.py < {"client_id", "client_secret", "reply"}
Without `reply` it prints the URL to open. `reply` is the address the browser was sent to afterwards
(or only its code); the token is saved where `spotdl --user-auth` looks for it.
"""

import json
import os
import sys

from spotdl.utils.config import DEFAULT_CONFIG, ConfigError, get_cache_path, get_config
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

given = json.load(sys.stdin)
os.umask(0o077)  # the token must never be readable by others
try:
    config = get_config()
except ConfigError:
    config = {}
defaults = {**DEFAULT_CONFIG, **(config if config.get("load_config") else {})}
auth = SpotifyOAuth(
    client_id=given["client_id"] or defaults["client_id"],
    client_secret=given["client_secret"] or defaults["client_secret"],
    redirect_uri="http://127.0.0.1:9900/",  # these two are fixed in spotDL
    scope="user-library-read,user-follow-read,playlist-read-private",
    cache_handler=CacheFileHandler(get_cache_path()),
)
if not given["reply"]:
    print(json.dumps(auth.get_authorize_url()))
    sys.exit()
try:
    auth.get_access_token(auth.parse_response_code(given["reply"]), as_dict=False, check_cache=False)
except SpotifyOauthError as exc:
    sys.exit(f"Spotify refused the login: {exc}")
print(json.dumps(True))
