"""
Subcommands. Each module is only imported when one of its commands is asked for, or all of them are.

To add a command: create a module here that builds a `CommandSpec` and calls
`register(...)`, then name it in `built_in.py`.
"""

from .base import COMMANDS as COMMANDS
from .base import CommandSpec as CommandSpec
from .base import Context as Context
