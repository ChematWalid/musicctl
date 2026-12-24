"""
Moving the library to another place, so that at every moment one of the two is complete.

1. The plan is written down. 2. Every file gets its copy, which is compared (on one drive: a second name).
3. The config changes, in one step. 4. Players learn the new place. 5. The old files are deleted.
Until the third step the old library is the one in use and unchanged, after it the new one is complete:
broken off anywhere, the same command goes on.
"""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from ...app import open_app
from ...core.config import MusicConfig, expand_path
from ...core.copying import PART, Stamp, copy, link, place, same_content, stamp, stands_for
from ...core.progress import StepProgress, no_progress
from ...core.store import PlaylistStore
from ...errors import MusicctlError, UnreadableError, UnusableFileError, UsageError
from ...platform.drives import remove_probes, takes_hard_link
from ...platform.files import remove, settle, settle_all
from ...ui.plural import count
from .afterwards import tell_players
from .checking import check, prepare, size_of
from .clearing import clear, left_in
from .folders import INDEX, SONG_FILES, files_in, point_to
from .meter import Meter
from .plan import Journal, Plan, forget, load

log = logging.getLogger("musicctl")

PASSES = 5
GOES_ON = "Nothing is lost: the library in use is complete. The same command goes on where this one stopped"


@dataclass(frozen=True)
class Moved:
    """What a move did, or in a dry run would do.

    Attributes:
        linked: It was on one drive, so nothing had to be copied.
        size: Bytes of the songs.
        left: What is still in the old folders, as musicctl did not put it there or it was changed meanwhile.
        notes: What the user should know or do.
    """

    tracks: str
    playlists: str
    songs: int
    lists: int
    size: int
    linked: bool
    left: list[str]
    notes: list[str]


class _Mover:
    """The second step, which can be done again as often as needed: what is proven is not touched."""

    def __init__(self, cfg: MusicConfig, plan: Plan, tick: Meter) -> None:
        self.plan, self.meter = plan, tick
        self.journal = Journal(cfg.state_dir)
        self.store = PlaylistStore(point_to(cfg, plan.tracks, plan.playlists, plan.link_mode, dry_run=True))
        self.twins = {proof.stamp: proof.new for _, proof in self.journal.items()}

    def files(self) -> list[Path]:
        """All that is to be moved."""
        plan = self.plan
        return files_in(plan.old_tracks, SONG_FILES) + files_in(plan.old_playlists, frozenset({INDEX}))

    def run(self) -> None:
        """Make and compare copies until nothing is left to do, also of what comes or changes meanwhile."""
        for folder in (self.plan.tracks, self.plan.playlists):
            remove_probes(folder)
            for unfinished in folder.glob(f".musicctl-*{PART}"):
                remove(unfinished)
        for _ in range(PASSES):
            if not sum([self._bring(old) for old in self.files()]):
                return
        raise MusicctlError("The library is being changed by another program all the time. Close it first.")

    def _bring(self, old: Path) -> bool:
        """Whether there was something to do for `old`."""
        is_list = old.parent == self.plan.old_playlists
        new = (self.plan.playlists if is_list else self.plan.tracks) / old.name
        proof = self.journal.get(old)
        self.meter.begin(old)
        if proof and proof.new == new and proof.stamp == stamp(old) and stands_for(new, proof.stamp[0]):
            self.meter.end(old)
            return False
        make = self._list if is_list else self._song
        self.journal.add(old, new, make(old, new, proof is not None))
        self.meter.end(old)
        return True

    def _song(self, old: Path, new: Path, again: bool) -> Stamp:
        """
        Give one song its copy; `again`: there is one that is not right any more.

        A copy that is there may be from a move that broke off before it was noted. Two names of one file stay
        that.
        """
        mark = stamp(old)
        if old.is_symlink():
            return self._symlink(old, new, again)
        if not again and new.exists():
            return self._found(old, new, mark)
        if self.plan.linked:
            return link(old, new, again)
        twin = self.twins.get(mark)
        if twin and twin.exists() and takes_hard_link(twin, self.plan.tracks):
            link(twin, new, again)
            return mark
        self.twins[mark] = new
        return copy(old, new, self.meter.tick, again)

    def _found(self, old: Path, new: Path, mark: Stamp) -> Stamp:
        if stamp(old)[2:] != stamp(new)[2:] and not same_content(old, new, self.meter.tick):
            raise MusicctlError(f"{new} is there already and is something else than {old}.")
        return mark

    def _symlink(self, old: Path, new: Path, again: bool) -> Stamp:
        """
        A link of the user to a song elsewhere: it leads there from the new place too.

        Where there are no links, such as on FAT, it is the song itself.
        """
        mark, target = stamp(old), old.resolve()
        part = new.with_name(f".musicctl-{uuid.uuid4().hex}{PART}")
        try:
            os.symlink(target.name if target.parent == self.plan.old_tracks.resolve() else target, part)
        except OSError as exc:
            log.debug("%s becomes a file, as links are not possible: %s", new, exc)
            return copy(old, new, self.meter.tick, again=True)
        place(part, new, again=again or new.is_symlink())
        return mark

    def _list(self, old: Path, new: Path, again: bool) -> Stamp:
        """A playlist, whose paths have to lead to the songs from its new place, and its folder of links."""
        mark = stamp(old)
        written = self.store.codec.read(old)
        entries = self.store.from_here(written)
        if entries == written:
            mark = copy(old, new, again=True)
        else:
            part = new.with_name(f".musicctl-{uuid.uuid4().hex}{PART}")
            with part.open("x", encoding="utf-8") as file:
                file.write(self.store.codec.dumps(entries))
                file.flush()
                settle(file.fileno())
            os.utime(part, ns=(old.stat().st_atime_ns, old.stat().st_mtime_ns))
            if self.store.codec.read(part) != entries:
                raise UnusableFileError(f"The playlist {old} cannot be written to {new}.", new.parent)
            place(part, new, again=True)
        self.store.link(old.stem, entries)
        return mark


def move(
    cfg: MusicConfig, raw: str | Path, dry_run: bool = False, progress: StepProgress = no_progress
) -> Moved:
    """
    Move the library to the folder `raw`, or go on with a move there that was broken off.

    The caller holds the lock of the library. Nothing of an earlier move may prove anything in this one.

    Raises:
        UsageError: If that is no place for it, or another move has not ended.
        MusicctlError: If it cannot begin, or breaks off. The library in use is complete all the same.
    """
    folder = expand_path(raw)
    plan = load(cfg.state_dir)
    if plan is not None and plan.tracks.parent != folder:
        raise UsageError(
            f"A move to {plan.tracks.parent} has not ended: go on with it, or give it up.",
            action="show_library",
        )
    if dry_run:
        return _preview(cfg, plan or check(cfg, folder))
    try:
        if plan is None:
            plan = prepare(cfg, check(cfg, folder))
            forget(cfg.state_dir)
            plan.save(cfg.state_dir)
        return _go(cfg, plan, progress)
    except (OSError, UnreadableError) as exc:
        raise MusicctlError(
            f"The move broke off: {str(exc).rstrip('.')}. {GOES_ON}.", action="show_library"
        ) from exc
    except KeyboardInterrupt:
        log.warning("The move was stopped. %s.", GOES_ON)
        raise


def _go(cfg: MusicConfig, plan: Plan, progress: StepProgress) -> Moved:
    """The steps that are still to do. The new config is on its drive before anything is deleted."""
    if not (plan.tracks.is_dir() and plan.playlists.is_dir()):
        raise MusicctlError(
            f"{plan.tracks.parent} is not there any more. Connect its disk, then go on.",
            action="show_library",
        )
    used = (cfg.tracks_dir, cfg.playlists_dir)
    if used == (plan.old_tracks, plan.old_playlists):
        if not plan.old_tracks.is_dir():
            raise MusicctlError(
                f"The folder of the songs is not there: {plan.old_tracks}.", action="connect_disk"
            )
        files = files_in(plan.old_tracks, SONG_FILES)
        _Mover(cfg, plan, Meter(files, progress, reads_back=not plan.linked)).run()
        settle_all()
        cfg = point_to(cfg, plan.tracks, plan.playlists, plan.link_mode)
        settle_all(*filter(None, [cfg.path]))
    elif used != (plan.tracks, plan.playlists):
        raise UsageError(
            "The library was set to another folder since this move began: give the move up.",
            action="show_library",
        )
    journal = Journal(cfg.state_dir)
    notes = tell_players(open_app(cfg), plan)
    if busy := clear(plan, journal):
        notes.append(
            f"The library has moved, but {count(len(busy), 'old file')} cannot be deleted yet, such as {busy[0]}: "
            f"another program has it open. Close that, and the same command deletes the rest."
        )
    else:
        forget(cfg.state_dir)
    return _summary(cfg, plan, left_in(plan), notes)


def _summary(cfg: MusicConfig, plan: Plan, left: list[str], notes: list[str]) -> Moved:
    songs = files_in(cfg.tracks_dir, SONG_FILES)
    lists = files_in(cfg.playlists_dir, frozenset({INDEX}))
    audio = [file for file in songs if file.suffix.lower() != ".lrc"]
    if plan.link_mode:
        notes = [
            *notes,
            "The new drive has no links: the folders of playlists stay empty, the playlists work.",
        ]
    return Moved(
        str(plan.tracks),
        str(plan.playlists),
        len(audio),
        len(lists),
        size_of(songs),
        plan.linked,
        left,
        notes,
    )


def _preview(cfg: MusicConfig, plan: Plan) -> Moved:
    def known(path: Path) -> bool:
        if path.parent == plan.old_tracks:
            return path.suffix.lower() in SONG_FILES
        return path.suffix == INDEX or path.with_name(f"{path.name}{INDEX}").is_file()

    return _summary(cfg, plan, [path for path in left_in(plan) if not known(Path(path))], [])


def give_up(cfg: MusicConfig, dry_run: bool = False) -> tuple[Path, Path]:
    """
    Forget a move that has not ended, and delete nothing.

    Returns:
        The folder that is in use, and the one with files that nobody needs any more.

    Raises:
        UsageError: If there is none.
    """
    plan = load(cfg.state_dir)
    if plan is None:
        raise UsageError("No move of the library was broken off.")
    if not dry_run:
        forget(cfg.state_dir)
    switched = cfg.tracks_dir == plan.tracks
    folders = (plan.old_tracks.parent, plan.tracks.parent)
    return (folders[1], folders[0]) if switched else folders
