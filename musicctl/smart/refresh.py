"""Writing smart playlists into the store."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..core.config import MusicConfig
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..errors import MusicctlError
from ..ui.plural import count
from .context import EvalContext
from .engine import evaluate, to_entries
from .rules import SmartRule, rules_from_config

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class RefreshResult:
    """Outcome for one smart playlist."""

    name: str
    tracks: int


def refreshes_after_sync(cfg: MusicConfig) -> bool:
    """`[sync] refresh_smart`: whether a sync fills the smart playlists again (default on)."""
    return bool(cfg.section("sync").get("refresh_smart", True))


def configured_rules(cfg: MusicConfig) -> list[SmartRule]:
    """Rules from `[smart."<name>"]` tables."""
    return rules_from_config(cfg.section("smart"))


def refresh_rules(
    cfg: MusicConfig,
    store: PlaylistStore,
    rules: list[SmartRule],
    dry_run: bool = False,
    progress: StepProgress = no_progress,
) -> list[RefreshResult]:
    """
    Evaluate `rules` and overwrite their playlists.

    Raises:
        MusicctlError: If Tracks/ is missing (an unmounted drive would empty every playlist).
    """
    if rules and not dry_run and not cfg.tracks_dir.is_dir():
        raise MusicctlError(f"Songs folder is missing: {cfg.tracks_dir}; smart playlists were not rebuilt.")
    ctx = EvalContext(cfg, store, progress=progress)
    results: list[RefreshResult] = []
    for rule in rules:
        entries = to_entries(store, evaluate(rule, ctx))
        store.save(store.resolve(rule.name), entries, dry_run=dry_run)
        log.info("Smart playlist '%s': %s", rule.name, count(len(entries), "song"))
        results.append(RefreshResult(rule.name, len(entries)))
    ctx.save()
    return results
