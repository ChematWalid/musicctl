"""Song names: which version of a song a text names, and names without download noise."""

from __future__ import annotations

import re

from .naming import normalize_key

_VERSION_WORD = re.compile(
    r"\b(live|(re)?mix|acoustic|unplugged|slowed|sped|speed|nightcore|reverb|8d|instrumental|karaoke|cover|demo"
    r"|edit|extended|version|vip|bootleg|mashup|orchestral|stripped|clean|reprise)\b",
    re.IGNORECASE,
)
_CHANNEL_SUFFIX = re.compile(r"\s+-\s+Topic$|\s*VEVO$")

_CORE = r"official|audio|video|videoclip|lyrics?|visuali[sz]er|hd|hq|4k|uhd|720p|1080p|mv|m/v"
_FILLER = r"music|with|full|clip|in|hi-?res"
_DOWNLOAD_NOISE = re.compile(
    rf"\s*[\(\[](?:(?:{_FILLER})\s+)*(?:{_CORE})(?:\s+(?:{_CORE}|{_FILLER}))*[\)\]]"
    r"|\.(?:wmv|avi|flv|mov|mkv|mp4|mpe?g)$"
    rf"|\s*[|\-–—]\s*(?:official|lyrics?)(?:\s+(?:{_CORE}|{_FILLER}))+\s*$",  # noqa: RUF001
    re.IGNORECASE,
)
"""Every word must be noise, so "(Official Remix)" and "(Video Edit)" survive."""


def version_words(text: str) -> frozenset[str]:
    """Words in `text` that mark another recording of a song: live, remix, acoustic, slowed..."""
    return frozenset(m.group().casefold() for m in _VERSION_WORD.finditer(text))


def clean_artist(artist: str) -> str:
    """`artist` without YouTube's channel suffixes ("X - Topic", "XVEVO")."""
    return _CHANNEL_SUFFIX.sub("", artist).strip() or artist


def strip_download_noise(text: str) -> str:
    """`text` without "(Official Video)", "[HD]", "(Lyrics)" or a final "| Official Audio".

    Unlike `strip_noise`, credits such as "(feat. X)" and "(2011 Remaster)" stay: they belong in tags.
    """
    return _DOWNLOAD_NOISE.sub("", text).strip() or text


def clean_song(artist: str, title: str, known: str = "") -> tuple[str, str]:
    """
    Artist and title tags without download noise, nor the artist repeated in front of the title.

    `known` is the artist by another source: the tag may only name who uploaded a video.
    """
    artist, title = strip_download_noise(clean_artist(artist)), strip_download_noise(title)
    prefix, sep, rest = title.partition(" - ")
    names = {normalize_key(name) for name in (artist, known) if name}
    if sep and rest.strip() and normalize_key(prefix) in names:
        return prefix.strip(), rest.strip()
    return artist, title
