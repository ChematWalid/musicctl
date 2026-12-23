"""Whether what a search found is the same recording, and not a cover, a live version or another song."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .naming import fold, normalize_key, strip_noise

SECONDS = 5.0
"""How much the lengths of one recording differ between a file and a service."""
VERSIONS = re.compile(
    r"\b(live|remix|cover|sped[\s-]*up|slowed|instrumental|acoustic|karaoke|nightcore|reverb|demo|8d|extended"
    r"|orchestral|unplugged|tribute|mashup)(?:ed|e?s)?\b",
    re.IGNORECASE,
)
"""Words that name another version. They are looked for in the whole title: `strip_noise` may take them along."""
_SEPARATOR = re.compile(r",|;|/|&|\b(?:feat|ft|featuring|x|and)\b\.?", re.IGNORECASE)


@dataclass(frozen=True)
class Recording:
    """A song as a file or a service describes it. What is empty or 0 is not known, and so no difference."""

    title: str
    artists: tuple[str, ...] = ()
    seconds: float = 0.0
    album: str = ""


def _key(text: str) -> str:
    return normalize_key(fold(text)) or text.strip().casefold()  # a title may have no letter at all


def _versions(text: str) -> set[str]:
    return {re.sub(r"[\s-]", "", word.casefold()) for word in VERSIONS.findall(text)}


def _names(artists: Iterable[str]) -> list[str]:
    """Each artist, the first one first, and all of them as one: "A & B" may be a band or two artists."""
    listed = list(artists)
    parts = [part for name in listed for part in (name, *_SEPARATOR.split(name)) if part.strip()]
    return list(dict.fromkeys(map(_key, [*parts, " ".join(listed)])))


def _same_artist(one: Recording, other: Recording) -> bool:
    """Whether the main artist of one is among those of the other."""
    ours, theirs = _names(one.artists), _names(other.artists)
    leads = {_key(_SEPARATOR.split(song.artists[0])[0]) for song in (one, other)}
    return not leads.isdisjoint(set(ours) & set(theirs)) or ours[0] == theirs[-1] or theirs[0] == ours[-1]


def difference(wanted: Recording, found: Recording) -> str:
    """Why `found` is not the recording `wanted`, for people ("" when it is)."""
    odd = _versions(wanted.title) ^ _versions(found.title)
    # An album that is live has titles that do not say so.
    odd |= _versions(found.album) - _versions(f"{wanted.title} {wanted.album}") - _versions(found.title)
    if _key(strip_noise(wanted.title)) != _key(strip_noise(found.title)):
        return "another title"
    if wanted.artists and found.artists and not _same_artist(wanted, found):
        return "another artist"
    if odd:
        return f"only one of the two is “{min(odd)}”"
    apart = found.seconds - wanted.seconds
    if wanted.seconds and found.seconds and abs(apart) > SECONDS:
        return f"{abs(apart):.0f} seconds {'longer' if apart > 0 else 'shorter'}"
    return ""


def of_label(label: str, seconds: float = 0.0) -> Recording:
    """A song that is only known as `Artist - Title`."""
    artist, separator, title = label.partition(" - ")
    return Recording(title, (artist,), seconds) if separator else Recording(label, (), seconds)
