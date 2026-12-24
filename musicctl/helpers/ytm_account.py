"""
Ask YouTube Music whose login AUTH_FILE is.

Usage: ytm_account.py AUTH_FILE
Prints {"account": name}, or {"refused": reason} when YouTube no longer accepts the login.

Without a login, YouTube gives an answer in which `LookupError` is raised.
"""

import json
import sys

from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicServerError, YTMusicUserError

try:
    answer = {"account": YTMusic(sys.argv[1]).get_account_info()["accountName"]}
except json.JSONDecodeError:
    sys.exit("YouTube Music sent a web page instead of an answer. Try again later.")
except LookupError:
    answer = {"refused": "YouTube Music no longer accepts this login."}
except YTMusicUserError as exc:
    answer = {"refused": f"The saved login is damaged: {exc}"}
except YTMusicServerError as exc:
    if not any(f"HTTP {code}" in str(exc) for code in (401, 403)):
        raise
    answer = {"refused": "YouTube Music no longer accepts this login."}
print(json.dumps(answer))
