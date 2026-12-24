"""
YouTube Music browser authentication.

Usage: ytm_auth.py OUTPUT_FILE [HEADERS_FILE]
Without HEADERS_FILE the headers are read interactively from stdin.

The new login only replaces a working one once it is complete. Its file holds session cookies, and is never
readable by others, not even briefly.

Some requests, such as GET /establish_zw, have no header with the slot of the account. Then it is slot 0, the
first account that is signed in: right unless there are several.
"""

import hashlib
import json
import os
import re
import sys
import time

from ytmusicapi import setup
from ytmusicapi.exceptions import YTMusicUserError

output = sys.argv[1]
pending = f"{output}.new"
os.umask(0o077)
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
    print(
        "Note: no X-Goog-AuthUser header found; assuming account 0 (the first signed-in account).",
        file=sys.stderr,
    )
    headers_raw = headers_raw.rstrip("\n") + "\nX-Goog-AuthUser: 0\n"
try:
    setup(filepath=pending, headers_raw=headers_raw)
except YTMusicUserError as exc:
    sys.exit(f"YouTube Music login failed: {exc}")
ORIGIN = "https://music.youtube.com"
DROP_HEADERS = {
    "accept-encoding",
    "content-encoding",
    "content-length",
    "host",
    "connection",
    "te",
    "priority",
}


def ensure_browser_authorization(path):
    """
    Add `authorization: SAPISIDHASH ...` derived from the SAPISID cookie when the copied request
    had none (e.g. a plain GET). ytmusicapi uses this header to recognise browser credentials and
    recomputes it from the cookie for every request.

    Of the copied text, the request line and the transport headers go: the "br, zstd" of a browser makes
    YouTube send bodies that the HTTP client cannot decode.
    """
    with open(path, encoding="utf-8") as f:
        headers = json.load(f)
    for key in [k for k in headers if " " in k or k.lower() in DROP_HEADERS]:
        del headers[key]
    lower = {k.lower(): k for k in headers}
    if "authorization" in lower:
        _write(path, headers)
        return
    cookie = headers.get(lower.get("cookie", ""), "")
    match = re.search(r"(?:^|;\s*)(?:__Secure-3PAPISID|SAPISID)=([^;]+)", cookie)
    if not match:
        sys.exit("YouTube Music login failed: no SAPISID cookie found; copy headers while logged in.")
    stamp = str(int(time.time()))
    digest = hashlib.sha1(f"{stamp} {match.group(1)} {ORIGIN}".encode()).hexdigest()
    headers["authorization"] = f"SAPISIDHASH {stamp}_{digest}"
    headers.setdefault("origin", ORIGIN)
    _write(path, headers)


def _write(path, headers):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(headers, f, ensure_ascii=True, indent=4)


try:
    ensure_browser_authorization(pending)
    os.replace(pending, output)
finally:
    if os.path.exists(pending):
        os.remove(pending)
print(f"Saved credentials to {output} (mode 600).")
