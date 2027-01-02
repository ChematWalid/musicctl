"""`tarab doctor`: check the library and optionally repair what is safe to repair."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import suppress
from typing import Any

from ..actions import with_command
from ..core.damaged import DamagedFileError
from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL
from ..health import CHECKS, Finding
from ..ops.library.folders import refuse_missing
from ..ops.set_aside import damaged, set_aside
from ..ui.planned import planned
from ..ui.plural import count
from ..ui.prompt import confirm
from .base import CommandSpec, Context, register

ICONS = {"error": "✗", "warning": "!", "info": "·"}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `doctor`."""
    p.add_argument(
        "--fix", action="store_true", help="Repair fixable problems (playlist changes can be undone)"
    )
    p.add_argument("--only", nargs="+", default=[], metavar="CHECK", help="Run only these checks")
    p.add_argument(
        "--set-aside",
        action="store_true",
        help="Go on without the damaged files that hold your choices; they are kept. -n says what is lost",
    )
    p.add_argument("--list", action="store_true", help="List available checks")


def _told(finding: Finding, repaired: bool) -> str:
    """The message with what to do next. What a repair does is no news once it is done."""
    if finding.fixable and repaired:
        return with_command(finding.message, finding.action)
    text = finding.message + (" (fixable)" if finding.fixable else "")
    return with_command(f"{text}\n  {finding.advice}" if finding.advice else text, finding.action)


def _look(ctx: Context) -> list[Finding]:
    """What the checks find. One that needs a damaged file finds nothing: `state-files` tells about it."""
    checks = [(n, CHECKS.get(n)) for n in ctx.args.only] or list(CHECKS.items())
    findings: list[Finding] = []
    bar = ctx.steps()
    for idx, (name, check) in enumerate(checks, start=1):
        bar(idx, len(checks), f"Checking {name}")
        with suppress(DamagedFileError):
            findings += check.run(ctx.app)
    bar.finish("Checks done")
    return findings


def _repair(ctx: Context, findings: list[Finding]) -> dict[str, int]:
    """Repair what can be repaired; returns how much each check did."""
    by_check: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        if f.fixable:
            by_check[f.check].append(f)
    if not by_check:
        return {}
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
        fixed = {name: CHECKS.get(name).fix(ctx.app, items) for name, items in by_check.items()}
    ctx.refresh(ctx.store.names())
    return fixed


def _set_aside(ctx: Context) -> int:
    refuse_missing(ctx.cfg)
    files = damaged(ctx.cfg.state_dir)
    payload: dict[str, Any] = {
        "damaged": [{"path": str(f.path), "holds": f.holds, "lost": f.lost} for f in files], "aside": []
    }  # fmt: skip
    if not files:
        ctx.out.emit(payload, "The files with your choices can be read. Nothing was changed.")
        return 0
    said = [f"{f.path}, which holds {f.holds}. {f.lost}" for f in files]
    if ctx.dry_run:
        ctx.out.emit_plan(payload, planned("set aside", said))
        return 0
    if not ctx.out.json_mode:
        confirm("\n".join(["Set aside:", *said]))
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
        payload["aside"] = [str(path) for path in set_aside(ctx.store, damaged(ctx.cfg.state_dir)).values()]
    ctx.out.emit(payload, "\n".join(f"The damaged file is kept as {path}." for path in payload["aside"]))
    return 0


def _title(args: argparse.Namespace) -> str:
    if args.set_aside:
        return "Go on without damaged files"
    return "Repair the library" if args.fix and not args.list else ""


def run(ctx: Context) -> int:
    """Execute `doctor`. Returns 1 when errors remain."""
    if ctx.args.list:
        ctx.out.emit(
            [{"name": n, "description": c.description} for n, c in CHECKS.items()],
            "\n".join(f"{n:<18} {c.description}" for n, c in CHECKS.items()),
        )
        return 0
    if ctx.args.set_aside:
        return _set_aside(ctx)
    if ctx.args.fix:
        refuse_missing(ctx.cfg)
    findings = _look(ctx)
    fixed = _repair(ctx, findings) if ctx.args.fix and not ctx.dry_run else {}
    fixable = [f.message for f in findings if f.fixable]
    payload: dict[str, Any] = {"findings": [vars(f) for f in findings], "fixed": fixed}
    errors = [f for f in findings if f.severity == "error" and f.check not in fixed]
    code = EXIT_PARTIAL if errors else 0
    if ctx.args.fix and ctx.dry_run:
        ctx.out.emit_plan(payload, planned(f"fix {count(len(fixable), 'problem')}", fixable))
        return code
    lines = [f"{ICONS[f.severity]} [{f.check}] {_told(f, bool(fixed))}" for f in findings]
    lines.append(
        f"\n{count(len(findings), 'finding')}" + (f", fixed: {fixed}" if fixed else "")
        if findings
        else "All checks passed."
    )
    ctx.out.emit(payload, "\n".join(lines))
    return code


COMMAND = register(
    CommandSpec(
        "doctor",
        "Check library health (and --fix what is safe)",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title=_title,
        kind="task",
    )
)
