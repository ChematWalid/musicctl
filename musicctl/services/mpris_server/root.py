"""
The part of MPRIS that says which program this is.

It is without `from __future__ import annotations`: dbus-fast reads the signatures, and cannot read "None".
"""

from typing import Annotated

from dbus_fast import PropertyAccess
from dbus_fast.annotations import DBusBool, DBusSignature, DBusStr
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property

from .player import Player

READ = PropertyAccess.READ
DBusStrings = Annotated[list[str], DBusSignature("as")]


class Root(ServiceInterface):
    """`org.mpris.MediaPlayer2`: which program this is."""

    def __init__(self, player: Player) -> None:
        super().__init__("org.mpris.MediaPlayer2")
        self._player = player

    @dbus_method("Raise")
    def raise_window(self) -> None:
        """Nothing, as `CanRaise` says: music plays without a window too."""

    @dbus_method("Quit")
    async def quit(self) -> None:
        """End the player."""
        await self._player.act("stop")

    @dbus_property(READ, "CanQuit")
    def can_quit(self) -> DBusBool:
        """Always."""
        return True

    @dbus_property(READ, "CanRaise")
    def can_raise(self) -> DBusBool:
        """Never: no program can bring the window to the front for sure."""
        return False

    @dbus_property(READ, "HasTrackList")
    def has_track_list(self) -> DBusBool:
        """The queue is not offered."""
        return False

    @dbus_property(READ, "Identity")
    def identity(self) -> DBusStr:
        """The name for people."""
        return "musicctl"

    @dbus_property(READ, "DesktopEntry")
    def desktop_entry(self) -> DBusStr:
        """`gui/assets/musicctl-gui.desktop`, for its icon."""
        return "musicctl-gui"

    @dbus_property(READ, "SupportedUriSchemes")
    def supported_uri_schemes(self) -> DBusStrings:
        """It opens nothing."""
        return []

    @dbus_property(READ, "SupportedMimeTypes")
    def supported_mime_types(self) -> DBusStrings:
        """It opens nothing."""
        return []
