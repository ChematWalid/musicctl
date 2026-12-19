"""
Ask YouTube Music whose login AUTH_FILE is.

Usage: ytm_account.py AUTH_FILE
Prints {"account": name}, or {"refused": reason} when YouTube no longer accepts the login.
"""

import json
import sys

from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicServerError, YTMusicUserError

try:
    answer = {"account": YTMusic(sys.argv[1]).get_account_info()["accountName"]}
except LookupError:  # YouTube answered as it does to somebody who is not logged in
    answer = {"refused": "YouTube Music no longer accepts this login."}
except YTMusicUserError as exc:
    answer = {"refused": f"The saved login is damaged: {exc}"}
except YTMusicServerError as exc:
    if not any(f"HTTP {code}" in str(exc) for code in (401, 403)):
        raise
    answer = {"refused": "YouTube Music no longer accepts this login."}
print(json.dumps(answer))
