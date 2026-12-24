"""Writing smart playlists into the store."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..core.config import MusicConfig
from ..core.progress import StepProgress, no_progress
from ..core.store import PlaylistStore
from ..errors import MusicctlError, PlaylistNotFoundError, UsageError
from ..ui.plural import count
from .context import EvalContext
from .engine import evaluate, to_entries
from .rules import SmartRule, rules_from_config, same_name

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
    """Rules from `[smart."<name>"]` tables. One that cannot be understood is left out, with a warning."""
    rules = []
    for name, table in cfg.section("smart").items():
        try:
            rules += rules_from_config({name: table})
        except UsageError as exc:
            log.warning("%s. This rule is left out.", exc)
    return rules


def _all_used(name: str, uses: dict[str, set[str]]) -> set[str]:
    """`name`, the playlists that its rule names, those that theirs name, and so on."""
    found, todo = {name}, [name]
    while todo:
        new = uses.get(todo.pop(), set()) - found
        found |= new
        todo += new
    return found


def in_order(rules: list[SmartRule]) -> list[SmartRule]:
    """
    `rules` so that each comes after those whose playlists it uses. The others, and a circle, keep their order.

    A rule uses more playlists than any that it uses itself, and in a circle all use the same.
    """
    uses = {same_name(r.name): set(map(same_name, r.playlists)) for r in rules}
    return sorted(rules, key=lambda r: len(_all_used(same_name(r.name), uses)))


def refresh_rules(
    cfg: MusicConfig,
    store: PlaylistStore,
    rules: list[SmartRule],
    dry_run: bool = False,
    progress: StepProgress = no_progress,
) -> list[RefreshResult]:
    """
    Evaluate `rules` and overwrite their playlists, those that others use first.

    A rule that names a playlist that is gone is left out, with a warning: its own playlist stays as it is.

    Raises:
        MusicctlError: If Tracks/ is missing (an unmounted drive would empty every playlist).
    """
    if rules and not dry_run and not cfg.tracks_dir.is_dir():
        raise MusicctlError(
            f"Songs folder is missing: {cfg.tracks_dir}; smart playlists were not rebuilt.",
            action="connect_disk",
        )
    ctx = EvalContext(cfg, store, progress=progress)
    songs: dict[str, int] = {}
    for rule in in_order(rules):
        try:
            entries = to_entries(store, evaluate(rule, ctx))
        except PlaylistNotFoundError as exc:
            log.warning("The smart playlist '%s' stays as it is. %s", rule.name, exc)
            continue
        store.save(store.resolve(rule.name), entries, dry_run=dry_run)
        ctx.filled(rule.name, {entry.filename for entry in entries})
        log.info("Smart playlist '%s': %s", rule.name, count(len(entries), "song"))
        songs[rule.name] = len(entries)
    ctx.save()
    return [RefreshResult(rule.name, songs[rule.name]) for rule in rules if rule.name in songs]
