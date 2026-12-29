"""
Spotify login in two steps, with the app credentials and token file of spotDL.

Usage: spotify_auth.py < {"client_id", "client_secret", "reply", "check"}
Without `reply` it prints the URL to open. `reply` is the address the browser was sent to afterwards
(or only its code); the token is saved where `spotdl --user-auth` looks for it.
With `check` it prints {"account": name} for the saved token, {"refused": reason}, or {"unknown": reason}
when Spotify wants a pause. spotipy would sit that pause out, which can be a day; with a plain session it does not.

Nobody else can ever read the file with the token. The address and the scope are fixed in spotDL.
"""

import json
import os
import sys

import requests
from spotdl.utils.config import DEFAULT_CONFIG, ConfigError, get_cache_path, get_config
from spotipy import Spotify
from spotipy.cache_handler import CacheFileHandler
from spotipy.exceptions import SpotifyException
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError

TIMEOUT = 10
TOO_MANY = 429

given = json.load(sys.stdin)
os.umask(0o077)
try:
    config = get_config()
except ConfigError:
    config = {}
defaults = {**DEFAULT_CONFIG, **(config if config.get("load_config") else {})}
auth = SpotifyOAuth(
    client_id=given["client_id"] or defaults["client_id"],
    client_secret=given["client_secret"] or defaults["client_secret"],
    redirect_uri="http://127.0.0.1:9900/",
    scope="user-library-read,user-follow-read,playlist-read-private",
    cache_handler=CacheFileHandler(get_cache_path()),
    requests_timeout=TIMEOUT,
)


def pause(seconds):
    """What to tell when Spotify asks for a pause; `seconds` is its `Retry-After`."""
    hours = -(-int(seconds) // 3600) if seconds.isdigit() else 0
    when = f"in about {hours} hours" if hours > 1 else "in an hour"
    return f"Spotify gets too many requests and does not answer now. Try again {when}."


def account():
    """Whose token is saved; renews it when it is due."""
    try:
        token = auth.validate_token(auth.cache_handler.get_cached_token())
        if token is None:
            return {"refused": "The saved login lacks a permission that is needed now."}
        session = requests.Session()
        user = Spotify(token["access_token"], requests_session=session, requests_timeout=TIMEOUT).me()
    except SpotifyOauthError as exc:
        if exc.error != "invalid_grant":
            raise
        return {"refused": "Spotify no longer accepts this login."}
    except SpotifyException as exc:
        if exc.http_status == TOO_MANY:
            return {"unknown": pause(exc.headers.get("Retry-After", ""))}
        if exc.http_status != 401:
            raise
        return {"refused": "Spotify no longer accepts this login."}
    return {"account": user.get("display_name") or user["id"]}


if given.get("check"):
    print(json.dumps(account()))
    sys.exit()
if not given["reply"]:
    print(json.dumps(auth.get_authorize_url()))
    sys.exit()
try:
    auth.get_access_token(auth.parse_response_code(given["reply"]), as_dict=False, check_cache=False)
except SpotifyOauthError as exc:
    sys.exit(f"Spotify refused the login: {exc}")
print(json.dumps(True))
