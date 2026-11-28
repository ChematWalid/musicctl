"""Interactive YouTube Music browser authentication. Usage: ytm_auth.py OUTPUT_FILE"""

import os
import sys

from ytmusicapi import setup

print("Open https://music.youtube.com logged in, copy the request headers of an authenticated")
print("request (DevTools > Network > a 'browse' POST > Copy request headers), paste them below,")
print("then press Enter and Ctrl-D.\n")
setup(filepath=sys.argv[1])
os.chmod(sys.argv[1], 0o600)
print(f"\nSaved credentials to {sys.argv[1]} (mode 600).")
