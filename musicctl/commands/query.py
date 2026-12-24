"""`musicctl query "SOURCE | FILTER | ACTION ; COMMAND"`, also reachable as `musicctl "SOURCE | ..."`."""

from __future__ import annotations

import argparse
import logging
from typing import Any

from ..core.activity import Kind
from ..errors import ProgramMissingError, UsageError
from ..language.expr import FIELDS
from ..language.syntax import Source
from ..ops.library.folders import refuse_missing
from ..query.actions import targets
from ..query.base import Run, clauses
from ..query.checker import CommandPlan, Plan, Step, check
from ..query.evaluator import evaluate
from ..query.explain import as_data, as_text
from ..query.stages import STAGES
from ..query.text import track_table
from ..ui.plural import count
from .args import add_no_refresh
from .base import CommandSpec, Context, commands_by_name, register, run_command

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `query`."""
    p.add_argument(
        "text",
        nargs="*",
        metavar="PROGRAM",
        help="e.g. 'sync ; from Liked where genre:rap limit 9 | add Rap'",
    )
    p.add_argument("--explain", action="store_true", help="Print the checked program; run nothing")
    p.add_argument(
        "--words",
        action="store_true",
        help="Take every argument as one word, as `musicctl from 'My Mix'` does (default: join them)",
    )
    add_no_refresh(p)


def reference() -> str:
    """Every stage, clause and filter field, with one line of help each."""
    lines = ["Stages (details: musicctl query 'STAGE --help'):"]
    lines += [f"  {name:<10} {s.kind:<7} {s.help}" for name, s in STAGES.items()]
    heads = ", ".join(name for name, s in STAGES.items() if s.takes_clauses)
    lines += ["", f"Clauses, without '|' after {heads}:"]
    lines += [f"  {words:<10} like the stage {name}" for words, name in clauses().items()]
    lines += ["", "Every command can be a statement: 'sync spotify ; list Liked | add Mix'"]
    lines += ["", "Fields for `where`, `list --where`, and as options of sources (--genre pop):"]
    lines += [f"  {name:<12} {f.kind:<7} {f.help}" for name, f in FIELDS.items()]
    return "\n".join(lines)


def checked(args: argparse.Namespace, interactive: bool) -> list[Plan]:
    """The plan for the text in `args`."""
    source = Source.of_words(args.text) if args.words else Source(" ".join(args.text))
    return check(source, commands_by_name(), interactive) if source.text.strip() else []


def run_statement(ctx: Context, plan: Plan) -> int:
    """Run one statement as if it were the only one."""
    if isinstance(plan, CommandPlan):
        args = argparse.Namespace(**vars(ctx.args) | vars(plan.args))
        args.no_refresh = ctx.args.no_refresh or getattr(plan.args, "no_refresh", False)
        return run_command(plan.spec, Context(ctx.app, args, ctx.out))
    refuse_missing(ctx.cfg)
    state = Run(
        ctx.app,
        dry_run=ctx.dry_run,
        refresh=not ctx.args.no_refresh,
        lock_timeout=ctx.args.lock_timeout,
        show_progress=ctx.out.shows_progress,
        progress=ctx.steps(),
    )
    tracks = evaluate(plan.steps, state)
    state.close()
    rows, table = track_table(tracks, state.ctx.liked)
    message = "\n".join(state.messages) if state.reports else table
    ctx.out.emit({"tracks": rows, "actions": state.reports}, message)
    return state.exit_code


def run(ctx: Context) -> int:
    """Execute `query`. Stops at the first statement that fails, with its exit code."""
    plans = checked(ctx.args, ctx.app.interactive)
    if not plans:
        stages = {n: s.help for n, s in STAGES.items()}
        ctx.out.emit({"stages": stages, "fields": {n: f.help for n, f in FIELDS.items()}}, reference())
        return 0
    if ctx.args.explain:
        statements = as_data(plans)
        ctx.out.emit({"statements": statements}, as_text(statements))
        return 0
    try:
        return _run_all(ctx, plans)
    except ProgramMissingError as exc:
        raise _only_once(plans, exc) from None


def _run_all(ctx: Context, plans: list[Plan]) -> int:
    if len(plans) == 1 and not isinstance(plans[0], CommandPlan):
        return run_statement(ctx, plans[0])
    done: list[dict[str, Any]] = []
    try:
        for number, plan in enumerate(plans, start=1):
            ctx.out.data, ctx.out.only_missing = None, False
            code = run_statement(ctx, plan)
            done.append({"statement": plan.text, "exit_code": code, "data": ctx.out.data})
            if code:
                if number < len(plans):
                    ctx.out.only_missing = False
                    log.warning(
                        "Stopped after '%s': %s not run.",
                        plan.text,
                        count(len(plans) - number, "statement"),
                    )
                return code
    finally:
        ctx.out.data = {"statements": done}
    return 0


def _only_once(plans: list[Plan], missing: ProgramMissingError) -> ProgramMissingError:
    """`missing` for a program that may have done a part of its work: it is not to run again as it is."""
    if sum(bool(title) for plan in plans for title in _titles(plan)) > 1:
        missing.program = ""
    return missing


def _acts(step: Step) -> bool:
    """Whether it does more than to choose songs."""
    return step.stage.kind == "action" or bool(getattr(step.args, "merge", False))


def _titles(plan: Plan) -> list[str]:
    if isinstance(plan, CommandPlan):
        return [plan.spec.title_of(plan.args)]
    steps = [s for s in plan.steps if _acts(s)]
    return [f"{s.name.capitalize()} songs{_where(s)}" for s in steps]


def _where(step: Step) -> str:
    word, fillers = ("from", ["from"]) if step.name == "remove" else ("to", ["into", "to"])
    names = targets(getattr(step.args, "playlists", []), *fillers)
    return f" {word} {', '.join(names)}" if names else ""


def _kinds(plan: Plan) -> list[Kind]:
    """The kinds of what `_titles` names."""
    if isinstance(plan, CommandPlan):
        return [plan.spec.kind_of(plan.args)] if plan.spec.title_of(plan.args) else []
    kinds: dict[str, Kind] = {"play": "playback", "add": "task", "tag": "task", "duplicates": "task"}
    return [kinds.get(s.name, "change") for s in plan.steps if _acts(s)]


def kind(args: argparse.Namespace) -> Kind:
    """The kind that asks for most care among those of the statements."""
    found = [k for plan in checked(args, interactive=True) for k in _kinds(plan)]
    order: tuple[Kind, ...] = ("change", "task", "playback")
    return next((k for k in order if k in found), "change")


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run: what its statements change ("" if nothing, or if it is wrong)."""
    if args.explain:
        return ""
    try:
        plans = checked(args, interactive=True)
    except UsageError as exc:
        log.debug("Not recorded, because it will not run: %s", exc)
        return ""
    return "; ".join(t for plan in plans for t in _titles(plan) if t)


def secrets(args: argparse.Namespace) -> list[str]:
    """
    What the activity log must not contain: the secrets of every statement.

    The program may have written the secrets in another way, so its whole text counts too.
    """
    plans = checked(args, interactive=True)
    found = [s for p in plans if isinstance(p, CommandPlan) for s in p.spec.secrets_of(p.args)]
    return [*found, *args.text] if found else []


COMMAND = register(
    CommandSpec(
        "query",
        "Run a program such as 'recommend --genre rap | add Liked' (no text: list stages and fields)",
        configure,
        run,
        aliases=("q",),
        mutates=False,
        without_library=("*",),
        check=checked,
        title=title,
        kind=kind,
        secrets=secrets,
    )
)
