"""`tarab update`: whether there is a new version of Tarab itself, and putting it in place."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import replace
from typing import Any

from .. import __version__
from ..core.progress import StepProgress
from ..errors import UsageError
from ..ui.prompt import confirm
from ..updates import files, idle, installing, looking, memory
from ..updates.kinds import to_update
from ..updates.memory import Known
from ..updates.mode import AUTO, keep_together, mode
from ..updates.versions import is_version
from .base import CommandSpec, Context, register

NOW = "now"
MEGABYTE = 1_000_000
ALLOWED = {
    NOW: {"yes"},
    "check": {"if_due"},
    "install": {"if_idle", "after", "open_gui"},
    "skip": {"version"},
}
"""The options of each action."""
GOES_ON = (
    "The installer puts Tarab {} in place now, which takes about a minute. `tarab update check` says then "
    "whether it worked."
)


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `update`."""
    p.add_argument(
        "action",
        choices=[NOW, "check", "get", "install", "skip", "seen"],
        nargs="?",
        default=NOW,
        help="now (default): look, show what is new, ask and update; check: only look; get: only download; "
        "install: put it in place without a question; skip: no more word about VERSION; "
        "seen: forget why the last update did not work",
    )
    p.add_argument("version", nargs="?", metavar="VERSION", help="skip: such as 0.5.0")
    p.add_argument("-y", "--yes", action="store_true", help="now: do not ask")
    p.add_argument(
        "--if-due", action="store_true", help="check: at most once a day, and never with `update.mode` off"
    )
    p.add_argument(
        "--if-idle",
        action="store_true",
        help="install: what the timer of `update.mode` auto runs: nothing while the GUI is open, music plays "
        "or Tarab is busy",
    )
    p.add_argument("--after", type=int, metavar="PID", help="install: wait until this process has ended")
    p.add_argument(
        "--open-gui", action="store_true", help="install: open the GUI at the end, whatever happened"
    )


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for options of another action, and for what is no version."""
    given = {name for name in set().union(*ALLOWED.values()) if getattr(args, name) not in (None, False)}
    if wrong := sorted(given - ALLOWED.get(args.action, set())):
        options = ", ".join("a version" if it == "version" else f"--{it.replace('_', '-')}" for it in wrong)
        raise UsageError(f"`update {args.action}` does not take {options}.")
    if args.action == "skip" and not is_version(args.version):
        raise UsageError("Use `update skip VERSION`, with a version like 0.5.0.")


def describe(now: dict[str, Any], notes: bool = True) -> str:
    """The state for people."""
    lines = [f"The last update did not work: {now['failed']}"] if now["failed"] else []
    if not now["is_newer"]:
        lines.append(f"Tarab {now['installed']} is the newest version.")
        if not now["checked"]:
            lines[-1] = f"This is Tarab {now['installed']}. Nobody has looked for a newer version yet."
        return "\n".join(lines)
    skipped = " (skipped)" if now["skipped"] else ""
    here = "The command is up to date, but the GUI is" if now["only_gui"] else "This is"
    lines.append(f"Tarab {now['newest']} is available{skipped}. {here} {now['installed']}.")
    if notes and now["notes"]:
        lines += ["", now["notes"], ""]
    lines += [now["url"], now["why_not"] or "`tarab update` puts it in place."]
    return "\n".join(lines)


def _tell(ctx: Context, known: Known, looked: bool = False, text: str = "") -> None:
    now = looking.described(ctx.cfg, known, looked)
    ctx.out.emit(now, text or describe(now))


def _look(ctx: Context) -> Known:
    """Ask GitHub now. When that fails, the envelope has what is remembered."""
    try:
        return looking.look(ctx.cfg, ctx.dry_run)
    except BaseException:
        ctx.out.data = looking.described(ctx.cfg, memory.load(ctx.cfg.state_dir), looked=False)
        raise


def _progress(ctx: Context) -> StepProgress:
    """Percent for the bar and for the GUI, and megabytes beside them."""
    bar = ctx.progress()

    def update(done: int, total: int, name: str) -> None:
        megabytes = f"{done / MEGABYTE:.1f} of {total / MEGABYTE:.1f} MB"
        bar.update(done * 100 / total, f"{name}, {megabytes}")
        if done == total:
            bar.finish(name)

    return update


def _check(ctx: Context) -> None:
    if not ctx.dry_run:
        keep_together(ctx.cfg)
    if ctx.args.if_due:
        _tell(ctx, *looking.look_if_due(ctx.cfg, ctx.dry_run))
    else:
        _tell(ctx, _look(ctx), looked=True)


def _get(ctx: Context) -> None:
    known = _look(ctx)
    if not ctx.dry_run:
        installing.get(ctx.cfg, known, _progress(ctx))
    _tell(ctx, known, looked=True)


def _install(ctx: Context, known: Known) -> bool:
    """Returns whether the installer goes on with it, which then also opens the GUI."""
    open_gui = installing.gui_command(ctx.args.config) if ctx.args.open_gui else ()
    done = installing.install(ctx.cfg, known, _progress(ctx), open_gui)
    version = known.release.version if known.release else ""
    ctx.out.result = version if done else f"the installer of {version} goes on"
    text = f"Tarab {version} is in place." if done else GOES_ON.format(version)
    ctx.out.emit({"version": version, "done": done}, text)
    return not done


def _known_or_looked(ctx: Context) -> Known:
    """What `update get` got, also without a network; else the newest version."""
    known = memory.load(ctx.cfg.state_dir)
    if looking.is_new(known) and known.release:
        names = to_update(known.release).files(known.release)
        if files.are_here(ctx.cfg.state_dir, known.release, names):
            return known
    return _look(ctx)


def _why_not_by_itself(ctx: Context, known: Known) -> str:
    new = known.release
    if new is None or not looking.is_new(known) or new.version == known.skipped:
        return f"There is nothing newer than {__version__} to install."
    return (
        looking.why_not(to_update(new), known)
        or memory.why_not_again(known, new.version)
        or (installing.ANOTHER if installing.another_goes_on(ctx.cfg) else "")
        or idle.why_not_idle(ctx.cfg)
    )


def _install_if_idle(ctx: Context) -> bool:
    keep_together(ctx.cfg)
    if mode(ctx.cfg) != AUTO:
        _tell(ctx, memory.load(ctx.cfg.state_dir), text="`update.mode` is not auto: nothing is done.")
        return False
    known, looked = looking.look_if_due(ctx.cfg)
    if why := _why_not_by_itself(ctx, known):
        _tell(ctx, known, looked, f"{why} Nothing is done.")
        return False
    version = known.release.version if known.release else ""
    memory.change(ctx.cfg.state_dir, lambda now: memory.once_more(now, version))
    return _install(ctx, known)


def _install_now(ctx: Context) -> None:
    if ctx.dry_run:
        _tell(ctx, _known_or_looked(ctx))
        return
    goes_on = False
    try:
        with nullcontext() if ctx.args.if_idle else installing.remembered(ctx.cfg):
            if ctx.args.after is not None:
                installing.wait_for_end(ctx.args.after)
            goes_on = _install_if_idle(ctx) if ctx.args.if_idle else _install(ctx, _known_or_looked(ctx))
    finally:
        if ctx.args.open_gui and not (goes_on or installing.another_goes_on(ctx.cfg)):
            installing.open_the_gui(installing.gui_command(ctx.args.config))


def _now(ctx: Context) -> None:
    """Look, show, ask, update."""
    known = _look(ctx)
    now = looking.described(ctx.cfg, known, looked=True)
    if ctx.dry_run or not (now["is_newer"] and now["possible"]):
        ctx.out.emit(now, describe(now))
        return
    installing.refuse_if_busy(ctx.cfg, to_update(known.release))
    if not (ctx.args.yes or ctx.out.json_mode):
        ctx.out.emit(now, describe(now))
        confirm(
            f"Put Tarab {now['newest']} in place? Songs, playlists, settings and logins stay as they are."
        )
    _install(ctx, known)


def _remember(change: Callable[[Context, Known], Known]) -> Callable[[Context], None]:
    def run(ctx: Context) -> None:
        state_dir = ctx.cfg.state_dir
        known = change(ctx, memory.load(state_dir))
        if not ctx.dry_run:
            known = memory.change(state_dir, lambda now: change(ctx, now))
        _tell(ctx, known)

    return run


def _without_failure(ctx: Context, known: Known) -> Known:
    """An update that goes on is not forgotten."""
    attempt = known.attempt if known.attempt and known.attempt.goes_on else None
    return replace(known, failed="", attempt=attempt)


RUN: dict[str, Callable[[Context], None]] = {
    NOW: _now,
    "check": _check,
    "get": _get,
    "install": _install_now,
    "skip": _remember(lambda ctx, known: replace(known, skipped=ctx.args.version)),
    "seen": _remember(_without_failure),
}


def run(ctx: Context) -> int:
    """Execute `update`."""
    check(ctx.args)
    RUN[ctx.args.action](ctx)
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run. The timer mostly finds nothing to do, so its runs are not there."""
    return "Update Tarab" if args.action in (NOW, "install") and not args.if_idle else ""


COMMAND = register(
    CommandSpec(
        "update",
        "Look for a new version of Tarab itself, and put it in place",
        configure,
        run,
        mutates=False,
        without_settings=("*",),
        without_library=("*",),
        interactive=(NOW, "install"),
        title=title,
        kind="task",
        check=check,
    )
)
