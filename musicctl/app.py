"""
Composition root: builds the objects commands work with from a loaded config.

This is the only place that wires layers together (store <- sinks), so commands and
operations depend on interfaces, not on concrete players.

Importing the packages of formats, histories, sources and genres registers what is built in.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import formats as _formats  # noqa: F401
from . import history as _history  # noqa: F401
from . import sources as _sources  # noqa: F401
from . import tagging as _tagging  # noqa: F401
from .core.config import MusicConfig
from .core.models import PlaylistEntry
from .core.progress import StepProgress, no_progress
from .core.store import Exporter, PlaylistStore
from .remotes import REMOTES
from .sinks import Sink, enabled_sinks
from .smart.context import EvalContext
from .smart.warm import WarmContext


@dataclass(frozen=True)
class App:
    """Everything a command needs: config, the store, and the active sinks.

    Attributes:
        warm: Library data kept between commands (set by `musicctl serve`).
        interactive: Whether a user is there to answer prompts or stop a player.
    """

    cfg: MusicConfig
    store: PlaylistStore
    sinks: tuple[Sink, ...]
    warm: WarmContext | None = None
    interactive: bool = True

    def context(self, progress: StepProgress = no_progress) -> EvalContext:
        """Tags, lyrics, plays and playlist membership for filters and searches."""
        if self.warm is not None:
            return self.warm.get(self.cfg, self.store, progress)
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
        for sink in self.sinks:
            if sink.name not in REMOTES.names():
                sink.remove(self.cfg, playlist, dry_run)

    def no_refresh_result(self) -> dict[str, bool]:
        """The `refreshed` payload reported when refreshing was skipped."""
        return {sink.name: False for sink in self.sinks}


def open_app(cfg: MusicConfig) -> App:
    """Build an `App`: enabled sinks become exporters of the playlist store."""
    sinks = tuple(enabled_sinks(cfg))

    def make_exporter(sink: Sink) -> Exporter:
        def export(name: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
            sink.export(cfg, name, entries, dry_run)

        return export

    store = PlaylistStore(cfg, exporters=[make_exporter(s) for s in sinks])
    return App(cfg=cfg, store=store, sinks=sinks)
