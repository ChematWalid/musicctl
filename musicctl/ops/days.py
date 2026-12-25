"""
What becomes of the songs of a daily playlist when it goes, and how they come back.

A day goes at two moments only: when there are more than `[recommend] daily_keep`, and when its weekday is made
again. `services/daily_cleanup.py` decides for each song. Whatever cannot be known keeps the song.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from ..app import App
from ..core.config import MusicConfig
from ..core.store import PlaylistStore
from ..errors import MusicctlError
from ..platform.reading import read_if_there
from ..services import daily, daily_runs
from ..services.daily import DailySettings
from ..services.daily_cleanup import DELETE, is_spared, is_undecided, why_it_stays
from ..services.daily_runs import Leaving, Made, Runs
from .day_facts import Facts
from .playlists import delete
from .trash import Batch, batches, discard, empty, put_back, put_back_some, songs_in

log = logging.getLogger("musicctl")

REASON = "day"
"""Why the trash has these files."""


@dataclass(frozen=True)
class Gone:
    """
    A day whose playlist went, or was replaced.

    Attributes:
        songs: The files that went with it.
        stays: The files that it had downloaded and that stay, each with the reason.
        batch: The id of the songs in the trash ("": none went).
    """

    playlist: str
    songs: list[str] = field(default_factory=list)
    stays: dict[str, str] = field(default_factory=dict)
    batch: str = ""


@dataclass(frozen=True)
class _Decided:
    gone: Gone
    undecided: Leaving
    spared: frozenset[str]


@dataclass(frozen=True)
class Before:
    """
    How it was before today's songs were downloaded.

    Attributes:
        files: The names of all files in the library.
        text: The playlist of this weekday, as its file was ("": there was none).
    """

    files: frozenset[str]
    text: str


def look(store: PlaylistStore, name: str) -> Before:
    """How it is now, before the playlist `name` is made."""
    tracks = store.cfg.tracks_dir
    files = frozenset(path.name for path in tracks.iterdir()) if tracks.is_dir() else frozenset()
    return Before(files, _text(store, name))


def _text(store: PlaylistStore, name: str) -> str:
    text = read_if_there(store.index_path(name))
    return "" if text is None else text or store.codec.dumps([])


def close(
    app: App, made: Made, files: Sequence[str], before: Before, chosen: DailySettings, dry_run: bool
) -> list[Gone]:
    """
    Note that `made` was downloaded and has `files` now; then let the days go for which there is no room.

    What stays is noted before any playlist goes, and playlists go before their songs: a run that breaks off
    leaves songs too many, never too few.
    """
    store, state_dir = app.store, app.cfg.state_dir
    made = replace(made, files=tuple(f for f in files if f not in before.files), after=chosen.daily_after)
    surplus = daily.too_many(store, chosen.daily_keep, made.name)
    runs = daily_runs.load(state_dir)
    last = runs.newest(made.name) if before.text else None
    replaced = [last] if last and last.made_on < made.made_on else []
    leaving = [*replaced, *(run for name in surplus if (run := runs.newest(name)))]
    facts = Facts(store, {made.name: set(files), **{name: set() for name in surplus}})
    decided = _decide_all(facts, leaving, runs.undecided, made.made_on, chosen)
    if dry_run:
        return [it.gone for it in decided]
    noted = daily_runs.change(state_dir, lambda now: _noted(daily.with_run(now, made), decided))
    texts = {made.name: before.text} | {name: _text(store, name) for name in surplus}
    went_now = {(run.name, run.made_on): texts[run.name] for run in leaving}
    delete(app, surplus)
    return [_remove(app.cfg, it, went_now) for it in decided] if noted else []


def _noted(runs: Runs, decided: Sequence[_Decided]) -> Runs:
    """`runs` with what was `decided`; with nothing decided, the undecided ones wait on."""
    spared = frozenset[str]().union(*(it.spared for it in decided))
    undecided = tuple(it.undecided for it in decided if it.undecided.files)
    return replace(runs.with_spared(spared), undecided=undecided if decided else runs.undecided)


def _decide_all(
    facts: Facts, leaving: Sequence[Made], waiting: Sequence[Leaving], today: date, chosen: DailySettings
) -> list[_Decided]:
    """The days that go now, and again those of which something was not known when they went."""
    if chosen.daily_after != DELETE:
        return []
    spare = chosen.daily_spare
    days = [
        _decide(facts, Leaving(run.name, run.made_on, today, run.files or ()), run.saved, spare)
        for run in leaving
        if run.after == DELETE
    ]
    again = [_decide(facts, day, False, spare) for day in waiting]
    return days + [replace(it, gone=replace(it.gone, stays={})) for it in again]


def _decide(facts: Facts, day: Leaving, saved: bool, spare: Collection[str]) -> _Decided:
    """What to do with each song that `day` downloaded."""
    songs = facts.of(day) if day.files else []
    reasons = {song.file: why_it_stays(song, DELETE, saved, spare) for song in songs}
    undecided = tuple(song.file for song in songs if is_undecided(song, saved, spare))
    noted = {song.file for song in songs if reasons[song.file] and (saved or is_spared(song, spare))}
    gone = Gone(
        day.name,
        [file for file, why in reasons.items() if not why],
        {file: why for file, why in reasons.items() if why},
    )
    return _Decided(gone, replace(day, files=undecided), frozenset(noted.difference(undecided)))


def _remove(cfg: MusicConfig, decided: _Decided, texts: Mapping[tuple[str, date], str]) -> Gone:
    """Move the songs of a day to the trash; one that cannot be moved stays. `texts` are the playlists that went."""
    gone, day, batch = decided.gone, decided.undecided, None
    if not gone.songs:
        return gone
    text = texts.get((day.name, day.made_on), "")
    try:
        batch, failed = discard(
            cfg.state_dir, cfg.tracks_dir, gone.songs, REASON, gone.playlist, day.made_on.isoformat(), text
        )
    except OSError as exc:
        log.warning("The songs of %s stay: %s", gone.playlist, exc)
        failed = gone.songs
    if failed:
        daily_runs.change(cfg.state_dir, lambda runs: runs.with_spared(failed))
    went = [file for file in gone.songs if file not in failed]
    log.info("Songs that went with %s: %s", gone.playlist, ", ".join(went))
    stays = gone.stays | dict.fromkeys(failed, "it could not be moved")
    return Gone(gone.playlist, went, stays, batch.id if batch and went else "")


def empty_old(cfg: MusicConfig, chosen: DailySettings, dry_run: bool) -> list[str]:
    """Delete songs for good that went with a day longer than `daily_trash_days` ago; returns their files."""
    if chosen.daily_after != DELETE:
        return []
    until, done = datetime.now(UTC) - timedelta(days=chosen.daily_trash_days), []
    for batch in _of_days(cfg):
        if batch.at >= until:
            continue
        there = songs_in(batch)
        try:
            if not dry_run:
                empty(batch)
        except OSError as exc:
            log.warning("%s could not be emptied: %s", batch.folder, exc)
            continue
        done += there
    return done


def _of_days(cfg: MusicConfig) -> list[Batch]:
    return [batch for batch in batches(cfg.state_dir) if batch.reason == REASON]


def bring_back(cfg: MusicConfig, playlist: str, files: Iterable[str], dry_run: bool) -> list[str]:
    """
    Move songs back that went with `playlist`, when it gets `files` again; returns those that are back.

    Of what went with another playlist only those of `files` come back that the library does not have.

    Raises:
        OSError: If one cannot be moved; the same call then does the rest.
    """
    wanted: set[str] = set(files)
    back: list[str] = []
    waiting = {file for day in daily_runs.load(cfg.state_dir).undecided for file in day.files}
    if not dry_run and wanted & waiting:
        daily_runs.give_to_library(cfg.state_dir, wanted & waiting)
    for batch in _of_days(cfg):
        if wanted.isdisjoint(batch.songs):
            continue
        if batch.playlist != playlist:
            back += _bring_back_some(cfg, batch, wanted.difference(back), dry_run)
            continue
        there = songs_in(batch)
        if not dry_run:
            daily_runs.give_to_library(cfg.state_dir, batch.songs)
            taken = put_back(batch, cfg.tracks_dir).taken
            for file in taken:
                log.warning("%s stays in %s: the library has another file of that name.", file, batch.folder)
            there = [file for file in there if file not in taken]
        back += there
    return back


def _bring_back_some(cfg: MusicConfig, batch: Batch, wanted: Collection[str], dry_run: bool) -> list[str]:
    songs = [name for name in songs_in(batch) if name in wanted and not (cfg.tracks_dir / name).exists()]
    if songs and not dry_run:
        daily_runs.give_to_library(cfg.state_dir, songs)
        put_back_some(batch, songs, cfg.tracks_dir)
    return songs


def let_earlier_go(
    state_dir: Path, exists: Callable[[str], bool], dry_run: bool
) -> tuple[list[str], list[str]]:
    """
    Treat the days that are there now as if they had been made with `daily_after = "delete"`.

    Returns:
        `(those days, days of which it is not known what they downloaded: their songs stay)`.
    """
    runs = daily_runs.read(state_dir)
    there = [run for run in runs.made if exists(run.name) and run == runs.newest(run.name) and not run.saved]
    known = [run.name for run in there if run.files is not None]

    def included(now: Runs) -> Runs:
        made = (replace(run, after=DELETE) if run.name in known else run for run in now.made)
        return replace(now, made=tuple(made))

    if known and not dry_run and not daily_runs.change(state_dir, included):
        raise MusicctlError("Nothing was changed.")
    return known, [run.name for run in there if run.files is None]
