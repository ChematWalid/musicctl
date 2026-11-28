"""
Scripts executed with spotDL's own interpreter, which bundles `spotapi`, `ytmusicapi`
and spotDL itself. They are run as files (`python <script> args`) through
`musicctl.download.spotdl_env.run_in_spotdl_env`, never imported by musicctl.
"""

from pathlib import Path

HELPERS_DIR = Path(__file__).parent
