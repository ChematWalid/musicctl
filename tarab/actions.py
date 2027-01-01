"""What a message can lead to. Its text names no command: a terminal prints it after the text, the window has a button."""

from __future__ import annotations

from typing import Literal

type Action = Literal[
    "",
    "undo",
    "versions",
    "preview_sync",
    "prune_orphans",
    "move_library",
    "show_library",
    "connect_disk",
    "keep_library",
    "full_disk",
    "add_songs",
    "add_song",
    "login_spotify",
    "login_ytmusic",
    "login_lastfm",
    "accounts",
    "install_programs",
    "update_programs",
    "edit_settings",
    "create_config",
    "restore_config",
    "set_aside",
    "set_secret",
    "smart_starters",
    "edit_rules",
    "count_plays",
    "import_history",
    "next_song",
    "refresh_players",
    "earlier_days",
    "choose_taste",
    "find_duplicates",
    "show_activity",
]
"""The name of one of `ACTIONS`, or "" for none."""

ACTIONS: dict[Action, str] = {
    "undo": "tarab undo",
    "versions": "tarab undo PLAYLIST --list",
    "preview_sync": "tarab -n sync",
    "prune_orphans": "tarab -n sync --prune-orphans",
    "move_library": "tarab library move FOLDER",
    "show_library": "tarab library",
    "connect_disk": "tarab library",
    "keep_library": "tarab library keep",
    "full_disk": "tarab library",
    "add_songs": "tarab library add FOLDER",
    "add_song": "tarab add URL -p PLAYLIST",
    "login_spotify": "tarab auth spotify",
    "login_ytmusic": "tarab auth ytmusic",
    "login_lastfm": "tarab auth lastfm",
    "accounts": "tarab auth status",
    "install_programs": "tarab setup",
    "update_programs": "tarab setup",
    "edit_settings": "tarab config edit",
    "create_config": "tarab config init",
    "restore_config": "tarab config restore",
    "set_aside": "tarab doctor --set-aside",
    "set_secret": "tarab config secret",
    "edit_rules": "tarab smart list",
    "smart_starters": "tarab smart starters",
    "count_plays": "tarab timer enable watch",
    "import_history": "tarab history import FILE",
    "next_song": "tarab player next",
    "refresh_players": "tarab refresh",
    "earlier_days": "tarab recommend days --include-earlier",
    "choose_taste": "tarab setup --genres GENRE --artists ARTIST",
    "find_duplicates": "tarab duplicates",
    "show_activity": "tarab activity",
}
"""Each with its command, where words in capitals stand for what the user has to fill in."""


def with_command(text: str, action: Action) -> str:
    """`text` for a terminal: the command is on a line of its own. One that only a newer Tarab knows has none."""
    command = ACTIONS.get(action)
    return f"{text}\n  {command}" if command else text


def login(service: str) -> Action:
    """The one that logs in to `service` ("" when there is no login for it)."""
    return next((name for name in ACTIONS if name == f"login_{service}"), "")
