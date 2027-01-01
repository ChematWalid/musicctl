"""External programs needed by the configured features."""

from __future__ import annotations

from collections.abc import Iterator

from ..app import App
from ..errors import TarabError
from ..platform.programs import find_program
from ..services.player import installed_players
from ..services.setup import PROGRAMS, Program
from .base import CHECKS, Finding, NoFix

SINK_BINARIES = {"mpd": ("MPD", "rmpc")}
"""What the player is called, and the program that it needs. Not cliamp: its sink is on for everybody, and does nothing where there is none."""


class BinariesCheck(NoFix):
    """The programs that `tarab setup` offers and those of enabled sinks are installed."""

    name = "binaries"
    description = "Required external programs are installed"

    def run(self, app: App) -> list[Finding]:
        """Report each missing program. Another player than mpv is as good."""
        needed = {name: it for name, it in PROGRAMS.items() if name != "mpv" or not installed_players()}
        findings = [
            Finding(
                self.name,
                "error",
                f"{name} is not installed. It is needed for {purpose}.",
                action="install_programs",
            )
            for name, purpose in _missing(needed)
        ]
        return findings + [
            Finding(
                self.name,
                "warning",
                f"Playlists for {SINK_BINARIES[sink.name][0]} are on, but {SINK_BINARIES[sink.name][1]} is not installed.",
                action="edit_settings",
                setting=f"sinks.{sink.name}.enabled",
            )
            for sink in app.sinks
            if sink.name in SINK_BINARIES and find_program(SINK_BINARIES[sink.name][1]) is None
        ]


def _missing(programs: dict[str, Program]) -> Iterator[tuple[str, str]]:
    for name, program in programs.items():
        try:
            program.find()
        except TarabError:
            yield name, program.purpose


CHECKS.register("binaries", BinariesCheck())
