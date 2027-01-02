"""
Word-level timing: enhanced LRC (`[mm:ss.xx]<mm:ss.xx>word <mm:ss.xx>word`) and an
estimate (a line's duration split across its words by syllables) when no source has it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .lrc import LyricLine, is_synced, stamp

_LINE = re.compile(r"^\[(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)\](.*)$")
_WORD = re.compile(r"<(\d{1,3}):(\d{1,2}(?:\.\d{1,3})?)>(.*?)(?=<\d{1,3}:\d|$)")
_VOWELS = re.compile(r"[aeiouyàâäéèêëîïôöùûüœæ]+|[؀-ۿ]{2}|[^\x00-\x7F]", re.IGNORECASE)
LAST_LINE_MS = 4000
MAX_LINE_MS = 10_000


@dataclass(frozen=True)
class Word:
    """One sung word starting at `ms` (text keeps its trailing space)."""

    ms: int
    text: str


@dataclass(frozen=True)
class WordLine:
    """A line with per-word timing.

    Attributes:
        ms: Line start in milliseconds.
        end: Line end in milliseconds.
        words: Words in order.
        estimated: True when timing was guessed, not measured.
    """

    ms: int
    end: int
    words: tuple[Word, ...]
    estimated: bool = False

    @property
    def text(self) -> str:
        """The full line."""
        return "".join(w.text for w in self.words).strip()


def _ms(minutes: str, seconds: str) -> int:
    return round((int(minutes) * 60 + float(seconds)) * 1000)


def syllables(word: str) -> int:
    """Rough syllable count (vowel groups; each non-Latin letter pair counts once), at least 1."""
    return max(1, len(_VOWELS.findall(word)))


def estimate(lines: list[LyricLine]) -> list[WordLine]:
    """Split each line's time across its words by syllable count."""
    out: list[WordLine] = []
    for idx, line in enumerate(lines):
        nxt = lines[idx + 1].ms if idx + 1 < len(lines) else line.ms + LAST_LINE_MS
        end = min(nxt, line.ms + MAX_LINE_MS)
        tokens = re.findall(r"\S+\s*", line.text) or [""]
        weights = [syllables(t) for t in tokens]
        total, acc, words = sum(weights), 0, []
        for token, weight in zip(tokens, weights, strict=True):
            words.append(Word(line.ms + (end - line.ms) * acc // total, token))
            acc += weight
        out.append(WordLine(line.ms, end, tuple(words), estimated=True))
    return out


def parse_enhanced(text: str) -> list[WordLine]:
    """Lines that carry word stamps (lines without them are skipped)."""
    raw: list[tuple[int, list[Word]]] = []
    for line in text.splitlines():
        match = _LINE.match(line.strip())
        if not match:
            continue
        start, rest = _ms(match.group(1), match.group(2)), match.group(3)
        timed = list(_WORD.finditer(rest))
        if not timed:
            continue
        words = [Word(_ms(m.group(1), m.group(2)), m.group(3)) for m in timed]
        first = rest[: timed[0].start()].lstrip()
        raw.append((start, [Word(start, first), *words] if first and not is_synced(first) else words))
    raw.sort(key=lambda item: item[0])
    return [
        WordLine(start, raw[i + 1][0] if i + 1 < len(raw) else words[-1].ms + 1000, tuple(words))
        for i, (start, words) in enumerate(raw)
    ]


def render_enhanced(lines: list[WordLine]) -> str:
    """Enhanced LRC text."""
    return (
        "\n".join(
            f"[{stamp(line.ms)}]" + "".join(f"<{stamp(w.ms)}>{w.text}" for w in line.words) for line in lines
        )
        + "\n"
    )


def current_word(line: WordLine, ms: int) -> tuple[int, float]:
    """Index of the word being sung and how far through it (0..1); (-1, 0) before the line."""
    idx = -1
    for i, word in enumerate(line.words):
        if word.ms <= ms:
            idx = i
    if idx < 0:
        return -1, 0.0
    end = line.words[idx + 1].ms if idx + 1 < len(line.words) else line.end
    return idx, max(0.0, min(1.0, (ms - line.words[idx].ms) / max(1, end - line.words[idx].ms)))
