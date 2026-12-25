"""`musicctl smart`: list, preview, save, delete or rebuild rule-based playlists."""

from __future__ import annotations

import argparse
import json
import logging
import tomllib
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Any

from ..core.lock import library_lock
from ..core.toml import set_key
from ..errors import NameTakenError, PlaylistNotFoundError, UsageError
from ..smart.rules import SmartRule, configured_rules, parse_rule, put_rule, same_name, stored_name
from ..smart.starters import STARTERS
from ..ui.plural import count
from .base import CommandSpec, Context, register

if TYPE_CHECKING:
    from ..smart.context import EvalContext

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `smart`."""
    p.add_argument("action", choices=list(ACTIONS), nargs="?", default="list")
    p.add_argument("names", nargs="*", metavar="NAME", help="Smart playlists (default: all)")
    p.add_argument(
        "--rule",
        metavar="JSON",
        help='save, preview: the rule, e.g. \'{"genre": ["rap"], "sort": "plays", "limit": 50}\'',
    )
    p.add_argument("--playlist", action="store_true", help="delete: delete the playlist too")
    p.add_argument(
        "--overwrite", action="store_true", help="save: the rule may replace a playlist that has none"
    )
    p.add_argument("--no-refresh", action="store_true", help="Skip refreshing players after rebuilding")


def _select(ctx: Context) -> list[SmartRule]:
    rules = configured_rules(ctx.cfg)
    if not ctx.args.names:
        return rules
    by_name = {same_name(r.name): r for r in rules}
    missing = [n for n in ctx.args.names if same_name(n) not in by_name]
    if missing:
        raise UsageError(
            f"No smart playlist named {', '.join(missing)} (defined: {', '.join(r.name for r in rules) or 'none'})"
        )
    return [by_name[same_name(n)] for n in ctx.args.names]


def _given_rule(args: argparse.Namespace, name: str) -> SmartRule:
    """The rule in `--rule`, checked like one in the config."""
    try:
        table = json.loads(args.rule)
    except (ValueError, RecursionError) as exc:
        raise UsageError(f"--rule is not valid JSON: {exc}") from exc
    if not isinstance(table, dict):
        raise UsageError('--rule must be a JSON object such as {"genre": ["rap"]}')
    rule = parse_rule(name, table)
    if rule.history:
        from ..history import HISTORY

        HISTORY.get(rule.history)
    return rule


def _row(ctx: Context, rule: SmartRule) -> dict[str, Any]:
    """A rule as `list` and `save` return it."""
    playlist = ctx.store.resolve(rule.name)
    built = ctx.store.exists(playlist)
    tracks = len(ctx.store.load(playlist)) if built else None
    return {"name": rule.name, "built": built, "tracks": tracks, **asdict(rule)}


def _list(ctx: Context) -> None:
    rules = _select(ctx)
    if not ctx.cfg.section("smart"):
        log.info("There are no smart playlists yet.", extra={"action": "smart_starters"})
    ctx.out.emit([_row(ctx, r) for r in rules], "\n".join(r.name for r in rules))


def _labels(rules: list[SmartRule], context: EvalContext) -> dict[str, list[str]]:
    """The songs of each rule. Among several, one that names a playlist that is gone only gets a warning."""
    from ..smart.engine import evaluate

    found = {}
    for rule in rules:
        try:
            found[rule.name] = [c.label for c in evaluate(rule, context)]
        except PlaylistNotFoundError as exc:
            if len(rules) == 1:
                raise
            log.warning("The smart playlist '%s' has no preview. %s", rule.name, exc)
    return found


def _preview(ctx: Context) -> None:
    rules = _select(ctx) if ctx.args.rule is None else [_given_rule(ctx.args, "")]
    bar = ctx.steps()
    ectx = ctx.app.context(bar)
    previews = _labels(rules, ectx)
    bar.finish("Tags ready")
    ectx.save()
    text = "\n".join(
        f"{name or 'Preview'} ({len(labels)}):\n" + "\n".join(f"  {label}" for label in labels[:30])
        for name, labels in previews.items()
    )
    ctx.out.emit(previews, text)


def _refresh(ctx: Context) -> None:
    from ..smart.refresh import refresh_rules

    rules = _select(ctx)
    if ctx.dry_run:
        results = refresh_rules(ctx.cfg, ctx.store, rules, dry_run=True, progress=ctx.steps())
    else:
        with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
            results = refresh_rules(ctx.cfg, ctx.store, rules, progress=ctx.steps())
    if rules and not results:
        names = ", ".join(r.name for r in rules)
        raise PlaylistNotFoundError(
            f"Not filled: {names}. A playlist that the rule names is gone.", action="edit_rules"
        )
    ctx.refresh([r.name for r in results])
    ctx.out.emit(
        [vars(r) for r in results], "\n".join(f"{r.name}: {count(r.tracks, 'song')}" for r in results)
    )


def _refuse_taken(ctx: Context, name: str) -> None:
    """Raises `NameTakenError` when a new rule would replace the songs of a playlist."""
    playlist = ctx.store.resolve(name)
    if not ctx.args.overwrite and ctx.store.exists(playlist):
        raise NameTakenError(
            f"There is a playlist '{playlist}'. The rule would replace its songs.\n"
            "Choose another name, or use --overwrite."
        )


def _save(ctx: Context) -> None:
    from ..ops.playlists import usable_name
    from .config_cmd import rewrite_config

    wanted = usable_name(ctx.args.names[0])
    rule = _given_rule(ctx.args, wanted)

    def edit(text: str) -> str:
        nonlocal rule
        stored = stored_name(tomllib.loads(text), wanted)
        if stored is None:
            _refuse_taken(ctx, wanted)
        rule = replace(rule, name=stored or wanted)
        return put_rule(text, rule)

    rewrite_config(ctx, edit)
    ctx.out.emit(_row(ctx, rule), f"Saved '{rule.name}'. Build it with: musicctl smart refresh")


def _delete(ctx: Context) -> None:
    """The library is locked first: when the library is busy, the rule stays too."""
    from ..ops.playlists import delete
    from .config_cmd import rewrite_config

    [name] = ctx.args.names
    deleted = ""

    def edit(text: str) -> str:
        nonlocal deleted
        stored = stored_name(tomllib.loads(text), name)
        if stored is None:
            raise UsageError(f"No smart playlist named {name}")
        deleted = stored
        return set_key(text, ("smart", stored), None)

    with_playlist = ctx.args.playlist
    locked = with_playlist and not ctx.dry_run
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout) if locked else nullcontext():
        app = replace(ctx.app, cfg=rewrite_config(ctx, edit))
        playlist = ctx.store.resolve(deleted)
        gone = with_playlist and ctx.store.exists(playlist)
        if gone:
            delete(app, [playlist], ctx.dry_run)
    text = f"Deleted the rule '{deleted}'"
    text += (
        f" and its playlist (musicctl undo '{playlist}' restores it)." if gone else "; its playlist stays."
    )
    ctx.out.emit({"deleted": deleted, "playlist": playlist if gone else None}, text)


def _starters(ctx: Context) -> None:
    rows = []
    for name, starter in STARTERS.items():
        rule = asdict(parse_rule(name, starter.rule))
        del rule["name"]
        rows.append({"name": name, "about": starter.about, "rule": rule})
    text = "\n".join(
        f"{name}: {s.about}\n  musicctl smart save '{name}' --rule '{json.dumps(s.rule)}'"
        for name, s in STARTERS.items()
    )
    ctx.out.emit(rows, text)


ACTIONS: dict[str, Callable[[Context], None]] = {
    "list": _list,
    "preview": _preview,
    "refresh": _refresh,
    "save": _save,
    "delete": _delete,
    "starters": _starters,
}


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` when the action cannot have these arguments, or for a bad rule."""
    action, names = args.action, args.names
    if action == "save" and (len(names) != 1 or args.rule is None):
        raise UsageError("Usage: musicctl smart save NAME --rule JSON")
    if action == "delete" and len(names) != 1:
        raise UsageError("Usage: musicctl smart delete NAME [--playlist]")
    if action == "starters" and names:
        raise UsageError("`smart starters` takes no names.")
    if args.playlist and action != "delete":
        raise UsageError("--playlist belongs to `smart delete`.")
    if args.overwrite and action != "save":
        raise UsageError("--overwrite belongs to `smart save`.")
    if args.rule is not None:
        if action != "save" and (action != "preview" or names):
            raise UsageError("--rule belongs to `smart save NAME` or to `smart preview` without a name.")
        _given_rule(args, names[0] if names else "")


def run(ctx: Context) -> int:
    """Execute `smart`."""
    check(ctx.args)
    ACTIONS[ctx.args.action](ctx)
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" when it changes nothing)."""
    names = ", ".join(args.names)
    texts = {
        "save": f"Save the smart playlist {names}",
        "delete": f"Delete the smart playlist {names}",
        "refresh": f"Update {names or 'the smart playlists'}",
    }
    return texts.get(args.action, "")


COMMAND = register(
    CommandSpec(
        "smart",
        "List, preview, save, delete or rebuild smart (rule-based) playlists",
        configure,
        run,
        mutates=False,
        check=check,
        title=title,
        kind=lambda args: "task" if args.action == "refresh" else "change",
    )
)
