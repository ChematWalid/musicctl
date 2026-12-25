"""
Subcommands. Importing this package registers every built-in command.

To add a command: create a module here that builds a `CommandSpec` and calls
`register(...)`, then import it below (the order sets `--help` order).
"""

from . import activity as activity
from . import add as add
from . import auth as auth
from . import backup as backup
from . import batch as batch
from . import browse as browse
from . import collections as collections
from . import completion as completion
from . import config_cmd as config_cmd
from . import cover as cover
from . import dedupe as dedupe
from . import diff as diff
from . import doctor as doctor
from . import duplicates as duplicates
from . import export as export
from . import history as history
from . import home as home
from . import import_cmd as import_cmd
from . import library as library
from . import likes as likes
from . import list_cmd as list_cmd
from . import lyrics as lyrics
from . import merge as merge
from . import phone as phone
from . import play as play
from . import player as player
from . import players as players
from . import playlist as playlist
from . import plugins as plugins
from . import pull as pull
from . import push as push
from . import query as query
from . import recommend as recommend
from . import refresh as refresh
from . import remove as remove
from . import restore as restore
from . import reveal as reveal
from . import scrobble as scrobble
from . import search as search
from . import serve as serve
from . import setup as setup
from . import show as show
from . import shuffle as shuffle
from . import slice_cmd as slice_cmd
from . import smart as smart
from . import stats as stats
from . import sync as sync
from . import tag as tag
from . import theme as theme
from . import timer as timer
from . import undo as undo
from . import unpin as unpin
from . import update as update
from . import watch as watch
from . import wrapped as wrapped
from .base import COMMANDS as COMMANDS
from .base import CommandSpec as CommandSpec
from .base import Context as Context
