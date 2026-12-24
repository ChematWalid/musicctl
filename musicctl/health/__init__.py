"""Library health checks for `musicctl doctor`. Importing registers every built-in check."""

from . import binaries as binaries
from . import duplicates as duplicates
from . import lock_state as lock_state
from . import lost_links as lost_links
from . import missing_songs as missing_songs
from . import orphans as orphans
from . import pins as pins
from . import playlist_entries as playlist_entries
from . import playlist_links as playlist_links
from . import secrets_perms as secrets_perms
from . import state_files as state_files
from .base import CHECKS as CHECKS
from .base import Check as Check
from .base import Finding as Finding
