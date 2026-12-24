"""
Run spotDL with the secret of the user's own Spotify app, which only this user can read in the environment.

Usage: MUSICCTL_SPOTIFY_CLIENT_SECRET=... spotdl_secret.py <spotdl arguments...>
"""

import os
import sys

from spotdl.console import console_entry_point

secret = os.environ.pop("MUSICCTL_SPOTIFY_CLIENT_SECRET")
sys.argv = ["spotdl", *sys.argv[1:], "--client-secret", secret]
console_entry_point()
