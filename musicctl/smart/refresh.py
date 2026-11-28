"""Writing smart playlists into the store."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..core.config import MusicConfig
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from .engine import EvalContext, evaluate, to_entries
from .rules import SmartRule, rules_from_config

log = logging.getLogger("musicctl")


@dataclass(frozen=True)
class RefreshResult:
    """Outcome for one smart playlist."""

    name: str
    tracks: int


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
    """Evaluate `rules` and overwrite their playlists."""
    ctx = EvalContext(cfg, store, progress=progress)
    results: list[RefreshResult] = []
    for rule in rules:
        entries = to_entries(store, evaluate(rule, ctx))
        store.save(store.resolve(rule.name), entries, dry_run=dry_run)
        log.info("Smart playlist '%s': %d track(s)", rule.name, len(entries))
        results.append(RefreshResult(rule.name, len(entries)))
    ctx.save()
    return results
