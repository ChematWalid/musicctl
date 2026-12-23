"""Stages that choose and sort tracks."""

from __future__ import annotations

import argparse
import random

from ..smart.context import Candidate
from ..smart.sorting import DESCENDING_BY_DEFAULT, NEEDS_PLAYS, SORTERS, sort_tracks
from .base import Run, stage


@stage(
    "where",
    "filter",
    "Tracks matching a filter: genre:rap AND (plays>3 OR added<30)",
    None,
    takes_filter=True,
    clauses=("where",),
)
def _where(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return [t for t in tracks if args.filter(t, run.ctx)]


def _sort_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("key", choices=sorted(SORTERS))
    p.add_argument("direction", nargs="?", choices=["asc", "desc"])
    p.add_argument("--reverse", action="store_true")


@stage(
    "sort",
    "filter",
    "Sort (plays, last_played and added: highest first)",
    _sort_options,
    clauses=("order by", "sort by"),
)
def _sort(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    if args.key in NEEDS_PLAYS:
        run.ctx.fill_plays(tracks)
    result = list(tracks)
    other_way = args.direction and (args.direction == "desc") != (args.key in DESCENDING_BY_DEFAULT)
    sort_tracks(result, args.key, args.reverse != bool(other_way))
    return result


def _count(p: argparse.ArgumentParser) -> None:
    p.add_argument("count", type=int, metavar="N")


@stage("limit", "filter", "The first N tracks", _count, clauses=("limit",))
def _limit(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return tracks[: max(args.count, 0)]


@stage("random", "filter", "N random tracks", _count)
def _random(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    return random.sample(tracks, max(min(args.count, len(tracks)), 0))
