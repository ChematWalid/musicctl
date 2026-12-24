"""Finding files with the same recording, as a stage and for the command."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from dataclasses import asdict

from ..errors import EXIT_PARTIAL
from ..ops.audio_duplicates import DuplicateReport, MergeResult, find_duplicates, merge_duplicates
from ..smart.context import Candidate
from ..ui.plural import count
from .base import Run, stage
from .sources import library


def duplicates_options(p: argparse.ArgumentParser) -> None:
    """Options of the `duplicates` stage and command."""
    p.add_argument(
        "--merge",
        action="store_true",
        help="Point playlists at the best file of each group and move the others to the trash folder",
    )


def duplicates(tracks: list[Candidate] | None, run: Run, merge: bool = False) -> DuplicateReport:
    """Find duplicate files among `tracks` (None: the library), merge them if asked, and report."""
    with run.writing() if merge else nullcontext():
        names = None if tracks is None else {t.filename for t in tracks}
        tags = {n: t for n, t in run.ctx.tags.items() if names is None or n in names}
        found = find_duplicates(run.cfg.tracks_dir, tags, run.progress)
        merging = merge and not run.dry_run
        result = merge_duplicates(run.store, found.groups) if merging else MergeResult()
    if result.playlists and run.refresh:
        run.app.refresh(result.playlists)
    if result.failed:
        run.exit_code = EXIT_PARTIAL
    lines = [f"keep {g.keep}\n" + "\n".join(f"     {name}" for name in g.others) for g in found.groups]
    lines += [f"not merged, they sound different: {' | '.join(pair)}" for pair in found.different_audio]
    files = sum(len(g.others) for g in found.groups)
    if merging and files:
        lines.append(
            f"Merged {len(result.merged)} of {count(files, 'file')}, updated {count(len(result.playlists), 'playlist')}; "
            f"the old files are in {result.trash}"
        )
    else:
        hint = " (merge them with --merge)" if files and not merge else ""
        lines.append(f"{count(files, 'duplicate file')} in {count(len(found.groups), 'group')}{hint}")
    if found.groups and not found.groups[0].confirmed:
        lines.append("Compared by name and length only: install fpcalc (Chromaprint) to compare the sound.")
    run.report("duplicates", "\n".join(lines), **asdict(found), **asdict(result))
    return found


@stage("duplicates", "either", "Songs stored in several files, the best one first", duplicates_options)
def _duplicates(args: argparse.Namespace, tracks: list[Candidate], run: Run) -> list[Candidate]:
    """Without `--merge` it only selects."""
    pool = tracks if args.piped else library(run)
    found = duplicates(pool, run, args.merge)
    by_name = {t.filename: t for t in pool}
    if not args.merge:
        run.reports.pop()
        run.messages.pop()
    elif not run.dry_run:
        return [by_name[g.keep] for g in found.groups]
    return [by_name[name] for g in found.groups for name in (g.keep, *g.others)]
