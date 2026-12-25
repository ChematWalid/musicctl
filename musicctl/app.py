"""
Composition root: builds the objects commands work with from a loaded config.

This is the only place that wires layers together (store <- sinks), so commands and
operations depend on interfaces, not on concrete players.

What only some commands need is imported when they ask for it: every command loads this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

from .core.config import MusicConfig
from .core.models import PlaylistEntry
from .core.progress import StepProgress, no_progress
from .core.store import PlaylistStore

if TYPE_CHECKING:
    from .sinks import Sink
    from .smart.context import EvalContext
    from .smart.warm import WarmContext


@dataclass(frozen=True)
class App:
    """Everything a command needs: config and the store.

    Attributes:
        warm: Library data kept between commands (set by `musicctl serve`).
        interactive: Whether a user is there to answer prompts or stop a player.
    """

    cfg: MusicConfig
    store: PlaylistStore
    warm: WarmContext | None = None
    interactive: bool = True

    @cached_property
    def sinks(self) -> tuple[Sink, ...]:
        """The active sinks."""
        from .sinks import enabled_sinks

        return tuple(enabled_sinks(self.cfg))

    def context(self, progress: StepProgress = no_progress) -> EvalContext:
        """Tags, lyrics, plays and playlist membership for filters and searches."""
        if self.warm is not None:
            return self.warm.get(self.cfg, self.store, progress)
        from .smart.context import EvalContext

        return EvalContext(self.cfg, self.store, progress=progress)

    def refresh(self, playlists: list[str], dry_run: bool = False, skip: str = "") -> dict[str, bool]:
        """
        Ask each enabled sink (except `skip`) to reload `playlists` (resolved, de-duplicated).

        One that is not there is left out: it would empty the playlist of that name on a service.
        """
        names = [n for n in dict.fromkeys(map(self.store.resolve, playlists)) if self.store.exists(n)]
        return {sink.name: sink.refresh(self.cfg, names, dry_run) for sink in self.sinks if sink.name != skip}

    def remove_from_players(self, playlist: str, dry_run: bool = False) -> None:
        """Drop `playlist` from local players. On a service it stays: it may be the original that was pulled."""
        from .remotes import REMOTES

        for sink in self.sinks:
            if sink.name not in REMOTES.names():
                sink.remove(self.cfg, playlist, dry_run)

    def no_refresh_result(self) -> dict[str, bool]:
        """The `refreshed` payload reported when refreshing was skipped."""
        return {sink.name: False for sink in self.sinks}


def open_app(cfg: MusicConfig) -> App:
    """Build an `App`: enabled sinks become exporters of the playlist store."""

    def export(name: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        for sink in app.sinks:
            sink.export(cfg, name, entries, dry_run)

    app = App(cfg=cfg, store=PlaylistStore(cfg, exporters=[export]))
    return app
