"""Runs checked pipelines."""

from __future__ import annotations

from collections.abc import Sequence

from ..errors import UsageError
from ..language.syntax import Source
from ..smart.context import Candidate
from .base import Run
from .checker import PipelinePlan, Step, check
from .playing import source_of


def evaluate(steps: Sequence[Step], run: Run) -> list[Candidate]:
    """Run the stages in order and return the tracks of the last one."""
    tracks: list[Candidate] = []
    if steps:
        run.source = source_of(steps[0].name, steps[0].args, run.store)
    for step in steps:
        tracks = step.stage.run(step.args, tracks, run)
        if keeps := step.keeps:
            tracks = [t for t in tracks if keeps(t, run.ctx)]
    return tracks


def execute(text: str, run: Run) -> list[Candidate]:
    """
    Check and run one pipeline, returning the tracks of its last stage.

    Raises:
        UsageError: On any mistake in the text, before anything runs.
    """
    plans = check(Source(text), interactive=run.app.interactive)
    if len(plans) != 1 or not isinstance(plans[0], PipelinePlan):
        raise UsageError("Expected one pipeline")
    return evaluate(plans[0].steps, run)
