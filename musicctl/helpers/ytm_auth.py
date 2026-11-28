"""
YouTube Music browser authentication.

Usage: ytm_auth.py OUTPUT_FILE [HEADERS_FILE]
Without HEADERS_FILE the headers are read interactively from stdin.
"""

import os
import sys

from ytmusicapi import setup
from ytmusicapi.exceptions import YTMusicUserError

output = sys.argv[1]
headers_raw = None
if len(sys.argv) > 2:
    with open(sys.argv[2], encoding="utf-8") as f:
        headers_raw = f.read()
else:
    print("Open https://music.youtube.com logged in, copy the request headers of a 'browse' POST")
    print("request (DevTools > Network), paste them below, then press Enter and Ctrl-D.\n")
    headers_raw = sys.stdin.read()
if (
    headers_raw is not None
    and "x-goog-authuser" not in headers_raw.lower()
    and "cookie:" in headers_raw.lower()
):
    # The account slot header is absent from some requests (e.g. GET /establish_zw); slot 0 is the
    # first signed-in Google account, which is right unless several accounts are signed in.
    print(
        "Note: no X-Goog-AuthUser header found; assuming account 0 (the first signed-in account).",
        file=sys.stderr,
    )
    headers_raw = headers_raw.rstrip("\n") + "\nX-Goog-AuthUser: 0\n"
try:
    setup(filepath=output, headers_raw=headers_raw)
except YTMusicUserError as exc:
    sys.exit(f"YouTube Music login failed: {exc}")
os.chmod(output, 0o600)
print(f"Saved credentials to {output} (mode 600).")
