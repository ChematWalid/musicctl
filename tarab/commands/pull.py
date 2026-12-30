"""`musicctl pull`: merge edits made on YouTube Music, Subsonic or Jellyfin into local playlists."""

from __future__ import annotations

import argparse
from typing import Any

from ..errors import EXIT_PARTIAL, UsageError
from ..ops.pull import Comparison, apply, compare
from ..remotes import REMOTES, known_playlists
from .args import add_no_refresh
from .base import CommandSpec, Context, register
from .none_got import tell_none_got


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `pull`."""
    p.add_argument("remote", metavar="SERVICE", help=", ".join(REMOTES.names()))
    p.add_argument(
        "playlists",
        nargs="*",
        metavar="PLAYLIST",
        help="Playlists to pull (default: all pushed or pulled before)",
    )
    p.add_argument(
        "--remove", action="store_true", help="Also remove the songs that were removed on the service"
    )
    add_no_refresh(p)


def describe(changes: Comparison) -> str:
    """The comparison as text (shared with `diff --remote`)."""
    removed = "Removed on" if changes.certain else "Missing on (not proven to be removed)"
    groups = [
        (f"Only on {changes.remote}", [t.label for _id, t in changes.added]),
        (f"{removed} {changes.remote}", changes.removed),
        (f"Removed here, still on {changes.remote}", changes.removed_locally),
        (f"Never seen on {changes.remote}", changes.only_local),
    ]
    lines = [f"{changes.playlist}: {len(changes.shared)} shared"]
    for title, names in groups:
        if names:
            lines += [f"{title}: {len(names)}", *(f"  {n}" for n in names)]
    if changes.hidden:
        lines.append(f"Unreadable entries on {changes.remote}: {changes.hidden}")
    return "\n".join(lines)


def _summary(changes: Comparison, done: dict[str, Any], remove: bool) -> str:
    text = f"{changes.playlist}: added {len(done['added'])}, removed {len(done['removed'])}"
    if done["failed"]:
        text += f", {done['failed']} failed"
    if changes.removed and not changes.certain:
        text += (
            f"\n  {len(changes.removed)} missing on {changes.remote}, kept: it has unreadable entries or the "
            "last push did not finish, so they may not have been removed. Check with `musicctl diff "
            f"{changes.playlist!r} --remote {changes.remote}`."
        )
    elif changes.removed and not remove:
        text += (
            f"\n  {len(changes.removed)} removed on {changes.remote}, kept here (use --remove to drop them)"
        )
    return text


def run(ctx: Context) -> int:
    """
    Execute `pull`. Every playlist is read before any is changed.

    A wrong name is reported before anything else. It is not pushed back to the same service, which would undo
    the removals that were not applied here.
    """
    args = ctx.args
    REMOTES.get(args.remote)
    names = args.playlists or [
        n for n in known_playlists(ctx.cfg.state_dir, args.remote) if ctx.store.exists(n)
    ]
    if not names:
        raise UsageError(f"Nothing was pushed to or pulled from {args.remote} yet: name a playlist.")
    unique = {ctx.store.resolve(n): n for n in names}
    comparisons = [compare(ctx.store, args.remote, n) for n in unique.values()]
    if ctx.dry_run:
        plan = [change for c in comparisons for change in c.changes(args.remove)]
        ctx.out.emit_plan([c.payload() for c in comparisons], plan)
        return 0
    tried = sum(not track.filename for c in comparisons for _id, track in c.added)
    results = [
        (c, apply(ctx.store, c, args.remove, ctx.progress(len(c.added)), ctx.changing)) for c in comparisons
    ]
    changed = [c.playlist for c, done in results if done["added"] or done["removed"]]
    with ctx.changing():
        ctx.refresh(changed, skip=args.remote)
    ctx.out.emit(
        [{**c.payload(), **done} for c, done in results],
        "\n".join(_summary(c, done, args.remove) for c, done in results),
    )
    withheld = args.remove and any(c.removed and not c.certain for c in comparisons)
    missing = sum(done["failed"] for _c, done in results)
    ctx.out.missing += missing
    ctx.out.only_missing = not withheld
    tell_none_got(ctx.out, tried, missing)
    return EXIT_PARTIAL if withheld or missing else 0


COMMAND = register(
    CommandSpec(
        "pull",
        "Merge edits made on a service into local playlists",
        configure,
        run,
        locks_itself=True,
        title=lambda args: f"Pull {', '.join(args.playlists) or 'playlists'} from {args.remote}",
        kind="task",
    )
)
