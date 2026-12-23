"""
What the title and the channel of a video on YouTube say about the song in it.

`core.same_song` compares two songs. This finds out which song a video may be: "Artist - Title (Official Video)
[4K]", a title alone on the channel of the artist, or both names in two scripts. Each way to read it is compared.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

from ..core.naming import fold, strip_noise
from ..core.same_song import SECONDS, Recording, difference, key, names, versions

TOPIC = " - Topic"
"""The end of the channels that YouTube makes itself, from what the labels send."""
LEEWAY = 30.0
"""How many seconds a video may have more or less than the song: a title before it, a pause after it."""
LONG_SECONDS = 15 * 60
"""Above it, a video whose song has no known length may be a mix, or the song again and again."""
OTHER_LETTERS = "its title is in other letters"
"""Why a video cannot be compared whose artist and length are right: Arabic letters for a Latin title, or so."""
NAMES_IN_OTHER_LETTERS = "its names are in other letters"
"""The same when the artist cannot be compared either: then nothing but the length may speak for a video."""
NOISE = frozenset(
    [
        "official",
        "officiel",
        "oficial",
        "music",
        "video",
        "videoclip",
        "clip",
        "audio",
        "lyric",
        "lyrics",
        "letra",
        "paroles",
        "with",
        "visualizer",
        "visualiser",
        "mv",
        "hd",
        "hq",
        "uhd",
        "4k",
        "8k",
        "1080p",
        "720p",
        "explicit",
        "clean",
        "remaster",
        "remastered",
        "color",
        "coded",
        "full",
        "song",
        "الفيديو",
        "الرسمي",
        "فيديو",
        "كليب",
        "الكليب",
        "حصريا",
        "كلمات",
        "الكلمات",
        "مع",
        "جودة",
        "عالية",
        "公式",
    ]
)
"""Words that say nothing about the recording, as `fold` writes them."""
PHRASES = re.compile(
    r"(?:(?:album|original|official|single) version|original mix|(?:taken )?from .*|prod\b.*)", re.I
)
"""The same, for words that say something when they are alone."""
SOMETHING_ELSE = re.compile(
    r"\b(hours?|loop(?:ed)?|(?<!original )mix|medley|full album|playlist|reactions?|tutorial|lesson|karaoke|parody|shorts|teaser"
    r"|trailer|concert|session|type beat|bass boosted)\b"
    "|(\u062d\u0641\u0644\u0629|\u0644\u0627\u064a\u0641|\u0631\u064a\u0645\u0643\u0633|\u0643\u0627\u0631\u064a\u0648\u0643\u064a|\u0645\u0633\u0631\u0639\u0629|\u0628\u062f\u0648\u0646 \u0645\u0648\u0633\u064a\u0642\u0649|\u0628\u0637\u064a\u0621)"
    "|(\u30e9\u30a4\u30d6|\u30ab\u30d0\u30fc|\u30ea\u30df\u30c3\u30af\u30b9|\u6b4c\u3063\u3066\u307f\u305f)",
    re.IGNORECASE,
)
"""More words that name another recording, or no song at all; `same_song.VERSIONS` has those of all services."""
_BRACKETS = re.compile(r"[(\[{\u3010]([^()\[\]{}\u3010\u3011]*)[)\]}\u3011]")
_SEPARATOR = re.compile(r"\s+[-\u2013\u2014~]\s+|\s*[|\u2022]\s*|:\s+")
_QUOTED = re.compile(r"^(.+?)\s*[\u201c\"\u300c\u300e](.+?)[\u201d\"\u300d\u300f]\s*$")
_GUESTS = re.compile(r"\s(?:feat|ft|featuring)\.?\s.*$", re.IGNORECASE)
_GUEST = re.compile(r"\b(?:feat|ft|featuring)\b\.?\s*([^()\[\]|]+)", re.IGNORECASE)
_OWNER = re.compile(r"\s*(?:vevo|\bofficial|\bmusic|\bchannel)$", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class Video:
    """A search result on YouTube.

    Attributes:
        seconds: 0 when it is not known, as for a live stream.
    """

    id: str
    title: str
    channel: str
    seconds: float = 0.0

    @property
    def url(self) -> str:
        """Its address."""
        return f"https://www.youtube.com/watch?v={self.id}"


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def _is_noise(text: str) -> bool:
    """Whether `text` says nothing about the recording. A year does not, beside other noise or in brackets."""
    return bool(PHRASES.fullmatch(text.strip())) or all(w in NOISE or w.isdecimal() for w in _words(text))


def _without_noise(title: str) -> str:
    """`title` without additions in brackets, behind a line or at the end, and without hashtags."""
    title = _BRACKETS.sub(lambda found: " " if _is_noise(found[1]) else found[0], re.sub(r"#\w+", "", title))
    for line in ("|", " - "):
        first, *parts = title.split(line)
        title = line.join((first, *(part for part in parts if not _is_noise(part))))
    words = title.split()
    while len(words) > 1 and _words(words[-1]) and _words(words[-1])[-1] in NOISE:
        words.pop()
    return " ".join(words)


def _is_latin(text: str) -> bool | None:
    """Whether the letters are Latin ones (None: some are, or there are none)."""
    found = {letter < "\u0250" for letter in text if letter.isalpha()}
    return found.pop() if len(found) == 1 else None


def _in_script_of(wanted: Recording, title: str) -> str:
    """`title` without the words in another script than `wanted`: they say the same once more."""
    latin = _is_latin(" ".join((wanted.title, *wanted.artists)))
    if latin is None:
        return title
    return re.sub(r"[^\W\d_]+", lambda word: "" if _is_latin(word[0]) is (not latin) else word[0], title)


def _owners(channel: str) -> list[str]:
    """The artists that a channel may belong to."""
    name = channel.removesuffix(TOPIC)
    return list(dict.fromkeys(filter(None, (name, _OWNER.sub("", name)))))


def _readings(wanted: Recording, video: Video) -> Iterator[Recording]:
    """The songs that the video may be."""
    clean = _without_noise(video.title)
    guests = tuple(_GUEST.findall(video.title))
    ours = _in_script_of(wanted, clean)
    for text in dict.fromkeys((video.title, clean, _GUESTS.sub("", clean), ours, _without_noise(ours))):
        for owner in _owners(video.channel):
            yield Recording(text, (owner,), video.seconds)
        if quoted := _QUOTED.match(text):
            yield Recording(quoted[2], (quoted[1],), video.seconds)
        parts = [part for part in _SEPARATOR.split(text) if _words(part)]
        for i in range(1, len(parts)):
            one, other = " - ".join(parts[:i]), " - ".join(parts[i:])
            yield Recording(other, (one, *guests), video.seconds)
            if wanted.artists:  # else the words of any other song fit too
                yield Recording(one, (other, *guests), video.seconds)
        title = key(strip_noise(wanted.title))
        if any(key(strip_noise(text)) in (name + title, title + name) for name in names(wanted.artists)):
            yield Recording(wanted.title, wanted.artists, video.seconds)  # both, with nothing between them


def _others(text: str) -> set[str]:
    return versions(text) | {"".join(found).casefold() for found in SOMETHING_ELSE.findall(text)}


def _without_the(song: Recording) -> Recording:
    return replace(song, artists=tuple(re.sub(r"^the\s+", "", name, flags=re.I) for name in song.artists))


def _by_words(asked: str, song: Recording) -> str:
    """`difference` for a search that does not say which of its words are the artist."""
    words, title = set(_words(asked)), set(_words(strip_noise(song.title)))
    known = title | {word for name in song.artists for word in _words(name)}
    if title <= words and words - NOISE <= known:
        return ""
    other = _other_letters(asked, " ".join((song.title, *song.artists)))
    return NAMES_IN_OTHER_LETTERS if other else "another title or artist"


def difference_of(wanted: Recording, video: Video, leeway: float = LEEWAY) -> str:
    """
    Why `video` is not the song `wanted`, for people ("" when it is).

    Args:
        wanted: Without an artist, its title is what somebody typed: the names in any order.
        leeway: How many seconds the lengths may differ.
    """
    if odd := _others(video.title) - _others(" ".join((wanted.title, *wanted.artists))):
        return f"it is “{min(odd)}”"
    reasons = []
    for song in _readings(wanted, video):
        if wanted.artists:
            why = _compare(_without_the(wanted), _without_the(song), leeway)
        else:
            why = _by_words(wanted.title, song) or difference(replace(wanted, title=song.title), song, leeway)
        if not why:
            return ""
        reasons.append(why)
    # The reading that fits best says most: only the length is wrong, or only the artist.
    return min(
        reasons,
        key=lambda why: (why == "another title", why == "another artist", why == NAMES_IN_OTHER_LETTERS),
    )


def _other_letters(one: str, other: str) -> bool:
    """Whether two texts are in different scripts. `fold`, because Latin letters may have any accents."""
    ours, theirs = (_is_latin(fold(strip_noise(text))) for text in (one, other))
    return ours is not None and theirs is not None and ours is not theirs


def _compare(wanted: Recording, song: Recording, leeway: float) -> str:
    """`difference`, which also says when names are in other letters and so cannot be compared."""
    why = difference(wanted, song, leeway)
    if why != "another title" or not _other_letters(wanted.title, song.title):
        return why
    song = replace(song, title=wanted.title)
    rest = difference(wanted, song, leeway)
    if rest != "another artist":
        return rest or OTHER_LETTERS
    if not _other_letters(" ".join(wanted.artists), " ".join(song.artists)):
        return why
    return difference(wanted, replace(song, artists=wanted.artists), leeway) or NAMES_IN_OTHER_LETTERS


def _doubt(wanted: Recording, video: Video) -> tuple[bool, int]:
    """How unsure it is that a video with the right names is the song: anybody may call a video anything."""
    longer = bool(wanted.seconds) and abs(video.seconds - wanted.seconds) > SECONDS
    if video.channel.endswith(TOPIC):
        return longer, 0
    owners = {name for owner in _owners(video.channel) for name in names([owner])}
    return longer, 1 if owners & set(names(wanted.artists)) else 2


def _strange_length(wanted: Recording, video: Video) -> str:
    if not video.seconds:
        return "its length is not known"
    if wanted.seconds or video.seconds <= LONG_SECONDS or video.channel.endswith(TOPIC):
        return ""
    minutes, seconds = divmod(round(video.seconds), 60)
    return f"it is {minutes // 60}:{minutes % 60:02d}:{seconds:02d} long, perhaps a mix"


def is_sure(wanted: Recording, video: Video) -> bool:
    """Whether a title in other letters is the song all the same: from its artist, and just as long."""
    near = bool(wanted.seconds and video.seconds) and abs(video.seconds - wanted.seconds) <= SECONDS
    return near and _doubt(wanted, video)[1] < 2


def pick(wanted: Recording, videos: Sequence[Video]) -> tuple[list[Video], list[str]]:
    """
    Those of `videos` that are the song `wanted`, the surest first, and for each video why it is not ("": it is).

    If none is, a title in other letters is taken when it is the only one that `is_sure`.
    """
    reasons = [difference_of(wanted, video) or _strange_length(wanted, video) for video in videos]
    fitting = [video for video, why in zip(videos, reasons, strict=True) if not why]
    if not fitting:
        other = [
            v for v, why in zip(videos, reasons, strict=True) if why == OTHER_LETTERS and is_sure(wanted, v)
        ]
        fitting = other if len(other) == 1 else []
    return sorted(fitting, key=lambda video: _doubt(wanted, video)), reasons
