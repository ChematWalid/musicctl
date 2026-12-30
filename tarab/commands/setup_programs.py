"""`musicctl setup --programs` and `--install`: the programs that musicctl uses."""

from __future__ import annotations

from dataclasses import asdict

from ..errors import EXIT_PARTIAL
from ..services import installing
from .base import Context


def tell_or_install(ctx: Context) -> int:
    """
    Tell which programs are there, or install some of them.

    The installer for Windows reads the lines: three fields with tabs between them, or a name and what came of it.
    """
    names = ctx.args.install or []
    if not names or ctx.dry_run:
        offers = [it for it in installing.offers() if not names or it.name in names]
        ctx.out.emit(
            [asdict(it) for it in offers], "\n".join(f"{it.name}\t{it.state}\t{it.text}" for it in offers)
        )
        return 0
    bar = ctx.steps()
    done = []
    for number, name in enumerate(names):
        bar(number, len(names), f"Installing {name}")
        done.append(installing.install(name))
    bar.finish("Programs installed")
    ctx.out.emit(
        [asdict(it) for it in done], "\n".join(f"{it.name}: {it.problem or 'installed.'}" for it in done)
    )
    return EXIT_PARTIAL if any(it.problem for it in done) else 0
