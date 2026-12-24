"""`musicctl doctor`: check the library and optionally repair what is safe to repair."""

from __future__ import annotations

import argparse
from collections import defaultdict
from typing import Any

from ..actions import with_command
from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL
from ..health import CHECKS, Finding
from ..ops.library.folders import refuse_missing
from ..ui.planned import planned
from ..ui.plural import count
from .base import CommandSpec, Context, register

ICONS = {"error": "✗", "warning": "!", "info": "·"}


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `doctor`."""
    p.add_argument(
        "--fix", action="store_true", help="Repair fixable problems (playlist changes can be undone)"
    )
    p.add_argument("--only", nargs="+", default=[], metavar="CHECK", help="Run only these checks")
    p.add_argument("--list", action="store_true", help="List available checks")


def _told(finding: Finding, repaired: bool) -> str:
    return finding.message + (" (fixable)" if finding.fixable and not repaired else "")


def _look(ctx: Context) -> list[Finding]:
    checks = [(n, CHECKS.get(n)) for n in ctx.args.only] or list(CHECKS.items())
    findings: list[Finding] = []
    bar = ctx.steps()
    for idx, (name, check) in enumerate(checks, start=1):
        bar(idx, len(checks), f"Checking {name}")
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


def run(ctx: Context) -> int:
    """Execute `doctor`. Returns 1 when errors remain."""
    if ctx.args.list:
        ctx.out.emit(
            [{"name": n, "description": c.description} for n, c in CHECKS.items()],
            "\n".join(f"{n:<18} {c.description}" for n, c in CHECKS.items()),
        )
        return 0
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
    lines = [
        f"{ICONS[f.severity]} [{f.check}] {with_command(_told(f, bool(fixed)), f.action)}" for f in findings
    ]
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
        title=lambda args: "Repair the library" if args.fix and not args.list else "",
        kind="task",
    )
)
