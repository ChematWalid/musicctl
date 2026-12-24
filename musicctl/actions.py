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
]
"""The name of one of `ACTIONS`, or "" for none."""

ACTIONS: dict[Action, str] = {
    "undo": "musicctl undo",
    "versions": "musicctl undo PLAYLIST --list",
    "preview_sync": "musicctl -n sync",
    "prune_orphans": "musicctl -n sync --prune-orphans",
    "move_library": "musicctl library move FOLDER",
    "show_library": "musicctl library",
    "connect_disk": "musicctl library",
    "keep_library": "musicctl library keep",
    "full_disk": "musicctl library",
    "add_songs": "musicctl library add FOLDER",
    "add_song": "musicctl add URL -p PLAYLIST",
    "login_spotify": "musicctl auth spotify",
    "login_ytmusic": "musicctl auth ytmusic",
    "login_lastfm": "musicctl auth lastfm",
    "accounts": "musicctl auth status",
    "install_programs": "musicctl setup",
    "update_programs": "musicctl setup",
    "edit_settings": "musicctl config edit",
    "create_config": "musicctl config init",
    "restore_config": "musicctl config restore",
    "set_aside": "musicctl doctor --set-aside",
    "set_secret": "musicctl config secret",
    "edit_rules": "musicctl smart list",
    "smart_starters": "musicctl smart starters",
    "count_plays": "musicctl timer enable watch",
    "import_history": "musicctl history import FILE",
    "next_song": "musicctl player next",
    "refresh_players": "musicctl refresh",
    "earlier_days": "musicctl recommend days --include-earlier",
    "choose_taste": "musicctl setup --genres GENRE --artists ARTIST",
}
"""Each with its command, where words in capitals stand for what the user has to fill in."""


def with_command(text: str, action: Action) -> str:
    """`text` for a terminal: the command is on a line of its own. One that only a newer musicctl knows has none."""
    command = ACTIONS.get(action)
    return f"{text}\n  {command}" if command else text


def login(service: str) -> Action:
    """The one that logs in to `service` ("" when there is no login for it)."""
    return next((name for name in ACTIONS if name == f"login_{service}"), "")
