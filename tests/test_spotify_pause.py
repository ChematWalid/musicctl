"""Spotify can ask for a pause of a day. The question whose login it is does not wait that long."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from musicctl.helpers import HELPERS_DIR

MODULES = {
    "requests.py": "class Session: pass\n",
    "spotdl/__init__.py": "",
    "spotdl/utils/__init__.py": "",
    "spotdl/utils/config.py": """
class ConfigError(Exception): pass
DEFAULT_CONFIG = {"client_id": "a", "client_secret": "b"}
def get_config(): raise ConfigError
def get_cache_path(): return "there"
""",
    "spotipy/__init__.py": """
import os
from requests import Session
from spotipy.exceptions import SpotifyException
class Spotify:
    def __init__(self, auth, requests_session=True, requests_timeout=5):
        assert isinstance(requests_session, Session), "it would sit the pause out"
    def me(self): raise SpotifyException(int(os.environ["STATUS"]), {"Retry-After": os.environ["PAUSE"]})
""",
    "spotipy/exceptions.py": """
class SpotifyException(Exception):
    def __init__(self, http_status, headers): self.http_status, self.headers = http_status, headers
""",
    "spotipy/cache_handler.py": """
class CacheFileHandler:
    def __init__(self, path): pass
    def get_cached_token(self): return {"access_token": "x"}
""",
    "spotipy/oauth2.py": """
class SpotifyOauthError(Exception): pass
class SpotifyOAuth:
    def __init__(self, cache_handler, requests_timeout, **_): self.cache_handler = cache_handler
    def validate_token(self, token): return token
""",
}


@pytest.mark.parametrize(
    ("status", "pause", "kind", "told"),
    [
        (429, "86400", "unknown", "in about 24 hours."),
        (429, "3601", "unknown", "in about 2 hours."),
        (429, "30", "unknown", "in an hour."),
        (429, "", "unknown", "in an hour."),
        (401, "", "refused", "no longer accepts this login."),
    ],
)
def test_the_helper_tells_of_the_pause(tmp_path: Path, status: int, pause: str, kind: str, told: str) -> None:
    for name, text in MODULES.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    env = os.environ | {
        "PYTHONPATH": str(tmp_path),
        "PYTHONDONTWRITEBYTECODE": "1",
        "STATUS": str(status),
        "PAUSE": pause,
    }
    request = json.dumps({"client_id": "", "client_secret": "", "check": True})
    cmd = [sys.executable, str(HELPERS_DIR / "spotify_auth.py")]
    done = subprocess.run(cmd, env=env, input=request, capture_output=True, encoding="utf-8", check=True)
    answer = json.loads(done.stdout)
    assert list(answer) == [kind] and answer[kind].endswith(told)
