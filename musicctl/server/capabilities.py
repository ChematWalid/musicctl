"""What a client can ask the server for."""

from __future__ import annotations

from typing import Any

from ..commands import COMMANDS
from ..language.expr import FIELDS
from ..query.stages import STAGES, RaisingParser, Stage


def known() -> dict[str, Any]:
    """Commands, pipeline stages and filter fields."""
    return {
        "commands": {
            name: {
                "help": spec.help,
                "aliases": spec.aliases,
                "mutates": spec.mutates,
                "refused": spec.interactive,
            }
            for name, spec in COMMANDS.items()
        },
        "stages": {
            name: {
                "kind": stage.kind,
                "help": stage.help,
                "usage": _usage(name, stage),
                "refused": stage.interactive,
            }
            for name, stage in STAGES.items()
        },
        "fields": {name: {"kind": f.kind, "help": f.help} for name, f in FIELDS.items()},
    }


def _usage(name: str, stage: Stage) -> str:
    if stage.configure is None:
        return f"{name} FILTER"
    parser = RaisingParser(prog=name, add_help=False)
    stage.configure(parser)
    return " ".join(parser.format_usage().removeprefix("usage: ").split())
