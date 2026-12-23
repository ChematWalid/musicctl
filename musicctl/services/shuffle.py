"""Random orders: every one equally likely, or one that prefers what was not heard lately."""

from __future__ import annotations

import heapq
import math
import random
from collections import Counter, deque
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from ..smart.context import Candidate, EvalContext, default_history
from .place import Draw, Shuffle, Song

APART = 3  # songs between two of one artist


def plain(count: int, rng: random.Random) -> list[int]:
    """The numbers below `count` in any order, each equally likely."""
    return rng.sample(range(count), count)


def weight(track: Candidate, now: datetime) -> float:
    """How likely the track is to come early: more if it is liked, less if it was just heard."""
    result = 1 + math.log2(1 + track.plays) / 4
    if track.last_played is None:
        return result
    age = now - track.last_played
    if age < timedelta(hours=24):
        return result * 0.2
    if age < timedelta(days=7):
        return result * 0.5
    return result * 1.5 if age > timedelta(days=60) else result


def smart(tracks: Sequence[Candidate], now: datetime, rng: random.Random) -> list[int]:
    """The indexes of `tracks` in a weighted random order, with the songs of an artist and an album apart."""
    # Each draw takes a track with the chance of its weight (Efraimidis and Spirakis).
    keys = [math.log(1 - rng.random()) / weight(track, now) for track in tracks]
    return _spread(tracks, sorted(range(len(tracks)), key=keys.__getitem__, reverse=True))


def _spread(tracks: Sequence[Candidate], order: Sequence[int]) -> list[int]:
    """
    `order`, changed as little as needed to keep the songs of an artist `APART`, and two of an album from
    following each other; with too many of one artist, as well as it goes.
    """
    left: dict[str, deque[int]] = {}  # places in `order`, by artist
    for place, i in enumerate(order):
        left.setdefault(tracks[i].artist.casefold() or f"\n{i}", deque()).append(place)  # unknown: one each
    sizes = Counter(map(len, left.values()))
    most = max(sizes, default=0)
    ready = [(places[0], artist) for artist, places in left.items()]
    heapq.heapify(ready)
    resting: deque[str] = deque()  # those who were just heard
    result: list[int] = []

    def album(place: int) -> str:
        return tracks[order[place]].tags.album.casefold()

    while len(result) < len(order):
        while not sizes[most]:
            most -= 1
        while len(resting) > APART or (resting and not ready):
            if places := left[artist := resting.popleft()]:
                heapq.heappush(ready, (places[0], artist))
        choice = ready
        if (most - 1) * (APART + 1) + sizes[most] >= len(order) - len(result):
            # The artists with the most songs left only just fit: one of them goes first.
            choice = [entry for entry in ready if len(left[entry[1]]) == most] or ready
        last = tracks[result[-1]].tags.album.casefold() if result else ""
        chosen = ready[0] if choice is ready else min(choice)
        if last and album(chosen[0]) == last:
            chosen = min((entry for entry in choice if album(entry[0]) != last), default=chosen)
        if chosen == ready[0]:
            heapq.heappop(ready)
        else:
            ready.remove(chosen)
            heapq.heapify(ready)
        place, artist = chosen
        sizes[len(left[artist])] -= 1
        left[artist].popleft()
        sizes[len(left[artist])] += 1
        resting.append(artist)
        result.append(order[place])
    return result


def drawer(context: Callable[[], EvalContext], rng: random.Random | None = None) -> Draw:
    """Draws orders; `context` is only asked for tags and plays if a smart one is wanted."""
    rng = rng or random.Random()

    def draw(mode: Shuffle, songs: Sequence[Song]) -> list[int]:
        if mode != "smart":
            return plain(len(songs), rng)
        ctx = context()
        plays, tags = ctx.file_plays(default_history(ctx.cfg), 0), ctx.tags
        tracks = []
        for song in songs:
            artist, _, title = song.label.partition(" - ")
            track = Candidate(song.file, song.label, artist if title else "", title, song.duration, 0)
            if known := tags.get(song.file):
                track.tags, track.artist = known, known.artist or track.artist
            if played := plays.get(song.file):
                track.plays, track.last_played = played.count, played.last_played
            tracks.append(track)
        return smart(tracks, ctx.now, rng)

    return draw
