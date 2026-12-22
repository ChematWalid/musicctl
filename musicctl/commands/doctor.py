"""`musicctl doctor`: check the library and optionally repair what is safe to repair."""

from __future__ import annotations

import argparse
from collections import defaultdict
from typing import Any

from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL
from ..health import CHECKS, Finding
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


def run(ctx: Context) -> int:
    """Execute `doctor`. Returns 1 when errors remain."""
    if ctx.args.list:
        ctx.out.emit(
            [{"name": n, "description": c.description} for n, c in CHECKS.items()],
            "\n".join(f"{n:<18} {c.description}" for n, c in CHECKS.items()),
        )
        return 0
    checks = [(n, CHECKS.get(n)) for n in ctx.args.only] or list(CHECKS.items())
    findings: list[Finding] = []
    bar = ctx.steps()
    for idx, (name, check) in enumerate(checks, start=1):
        bar(idx, len(checks), f"Checking {name}")
        findings += check.run(ctx.app)
    bar.finish("Checks done")
    fixed: dict[str, int] = {}
    if ctx.args.fix and not ctx.dry_run and any(f.fixable for f in findings):
        by_check: dict[str, list[Finding]] = defaultdict(list)
        for f in findings:
            if f.fixable:
                by_check[f.check].append(f)
        with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
            fixed = {name: CHECKS.get(name).fix(ctx.app, items) for name, items in by_check.items()}
        ctx.refresh(ctx.store.names())
    payload: dict[str, Any] = {"findings": [vars(f) for f in findings], "fixed": fixed}
    lines = [
        f"{ICONS[f.severity]} [{f.check}] {f.message}" + (" (fixable)" if f.fixable and not fixed else "")
        for f in findings
    ]
    lines.append(
        f"\n{count(len(findings), 'finding')}" + (f", fixed: {fixed}" if fixed else "")
        if findings
        else "All checks passed."
    )
    ctx.out.emit(payload, "\n".join(lines))
    remaining_errors = [f for f in findings if f.severity == "error" and f.check not in fixed]
    return EXIT_PARTIAL if remaining_errors else 0


COMMAND = register(
    CommandSpec(
        "doctor",
        "Check library health (and --fix what is safe)",
        configure,
        run,
        mutates=False,
        title=lambda args: "Repair the library" if args.fix and not args.list else "",
        kind="task",
    )
)
