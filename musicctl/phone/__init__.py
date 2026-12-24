"""
The library for music apps on the phone, which speak the Subsonic API (https://www.subsonic.org/pages/api.jsp).

It is the only part of musicctl that others in a network can reach. So it is apart from `server/`, which runs
commands: nothing in here imports `server`, `commands`, `query` or `cli`.
"""

from .api import Api
from .library import Library
from .login import Login
from .transport import PhoneServer

__all__ = ["Api", "Library", "Login", "PhoneServer"]
