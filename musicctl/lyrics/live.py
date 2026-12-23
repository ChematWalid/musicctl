"""Full-screen synced lyrics that follow the player (curses, Catppuccin Mocha colours)."""

from __future__ import annotations

import contextlib
import curses
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from ..core.fsutil import atomic_write_text
from ..ui.rtl import VisualToken, has_rtl, terminal_mode, visual_line, visual_order
from .files import FileLyrics, read, read_words
from .lrc import LyricLine, current_index
from .player import Playback, PlayerFollower
from .words import WordLine, current_word

RTL_MODE = terminal_mode()


def display(text: str) -> str:
    """Text as the terminal should draw it (shaped, right-to-left where needed)."""
    return visual_line(text, RTL_MODE)


log = logging.getLogger("musicctl")

FRAME_MS = 50
OFFSET_STEP = 0.1
# Catppuccin Mocha in the 256-colour palette: mauve, text, subtext, overlay, surface, sky
PALETTE = {"accent": 183, "text": 189, "sub": 146, "dim": 103, "faint": 60, "head": 117}
INSTRUMENTAL = "♪  ♪  ♪"


@dataclass
class ViewState:
    """What the view shows right now."""

    path: str = ""
    lyrics: FileLyrics | None = None
    words: list[WordLine] | None = None
    offset: float = 0.0


class Offsets:
    """Per-track timing corrections (`lyrics_offsets.json`), seconds added to the position."""

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / "lyrics_offsets.json"
        try:
            self.values: dict[str, float] = (
                json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
            )
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Ignoring unreadable %s: %s", self.path, exc)
            self.values = {}

    def get(self, track: str) -> float:
        """Offset for `track` (0 when unset)."""
        return float(self.values.get(track, 0.0))

    def set(self, track: str, value: float) -> None:
        """Store an offset (0 removes it)."""
        if abs(value) < 1e-6:
            self.values.pop(track, None)
        else:
            self.values[track] = round(value, 2)
        atomic_write_text(self.path, json.dumps(self.values, indent=1, ensure_ascii=False))


def _init_colors() -> dict[str, int]:
    curses.start_color()
    curses.use_default_colors()
    pairs: dict[str, int] = {}
    for idx, (name, color) in enumerate(PALETTE.items(), start=1):
        curses.init_pair(idx, color if curses.COLORS >= 256 else -1, -1)
        pairs[name] = curses.color_pair(idx)
    return pairs


def _fit(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(1, width - 1)] + "…"


def _center(win: curses.window, row: int, text: str, attr: int) -> None:
    height, width = win.getmaxyx()
    if 0 <= row < height:
        text = _fit(text, width - 2)
        win.addstr(row, max(0, (width - len(text)) // 2), text, attr)


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def draw_header(win: curses.window, playback: Playback, now: float, colors: dict[str, int]) -> None:
    """Title and a progress bar."""
    _height, width = win.getmaxyx()
    _center(win, 1, f"♪  {display(playback.title) or 'Nothing playing'}", colors["head"] | curses.A_BOLD)
    bar_width = max(10, min(50, width - 20))
    filled = int(bar_width * (now / playback.duration)) if playback.duration else 0
    bar = "━" * filled + "─" * (bar_width - filled)
    _center(win, 2, f"{_clock(now)}  {bar}  {_clock(playback.duration)}", colors["dim"])


def _line_attr(distance: int, colors: dict[str, int]) -> int:
    if distance < 0:
        return colors["dim"] if distance == -1 else colors["faint"]
    return colors["sub"] if distance == 1 else colors["dim"]


def draw_karaoke(win: curses.window, row: int, line: WordLine, now_ms: int, colors: dict[str, int]) -> None:
    """
    The current line, word by word: sung words in the accent colour, the current word filling
    up (from the right for right-to-left words). Arabic is shaped and laid out right to left.
    """
    _height, width = win.getmaxyx()
    if not line.text:
        _center(win, row, INSTRUMENTAL, colors["accent"] | curses.A_BOLD)
        return
    words = [w.text.strip() for w in line.words]
    tokens = (
        visual_order(words, RTL_MODE)
        if RTL_MODE != "off" and has_rtl(line.text)
        else [VisualToken(i, w, False) for i, w in enumerate(words)]
    )
    total = sum(len(t.text) for t in tokens) + len(tokens) - 1
    if total > width - 2:
        _center(win, row, display(line.text), colors["accent"] | curses.A_BOLD)
        return
    col = max(0, (width - total) // 2)
    idx, fraction = current_word(line, now_ms)
    sung, todo = colors["accent"] | curses.A_BOLD, colors["text"] | curses.A_BOLD
    for token in tokens:
        if token.index < idx:
            win.addstr(row, col, token.text, sung)
        elif token.index == idx:
            split = round(len(token.text) * fraction)
            if token.rtl:
                win.addstr(row, col, token.text[: len(token.text) - split], todo)
                win.addstr(row, col + len(token.text) - split, token.text[len(token.text) - split :], sung)
            else:
                win.addstr(row, col, token.text[:split], sung)
                win.addstr(row, col + split, token.text[split:], todo)
        else:
            win.addstr(row, col, token.text, todo)
        col += len(token.text) + 1


def draw_lines(win: curses.window, lines: list[WordLine], now_ms: int, colors: dict[str, int]) -> None:
    """Past lines above, the current line in the middle (word by word), upcoming lines below."""
    height, _width = win.getmaxyx()
    middle = 4 + (height - 6) // 2
    idx = current_index([LyricLine(line.ms, line.text) for line in lines], now_ms)
    for row in range(4, height - 1):
        line_idx = idx + (row - middle)
        if row == middle and idx >= 0:
            draw_karaoke(win, row, lines[idx], now_ms, colors)
        elif 0 <= line_idx < len(lines):
            _center(win, row, display(lines[line_idx].text) or INSTRUMENTAL, _line_attr(row - middle, colors))
        elif row == middle and idx < 0 and lines:
            _center(win, row, "·  ·  ·", colors["dim"])


def draw_plain(win: curses.window, lyrics: FileLyrics, colors: dict[str, int]) -> None:
    """Untimed or missing lyrics."""
    height, _width = win.getmaxyx()
    if lyrics.kind == "none":
        _center(win, height // 2, "No lyrics for this song — try: musicctl lyrics fix", colors["dim"])
        return
    _center(win, 4, "(lyrics not synced — musicctl lyrics fix can fetch timed ones)", colors["faint"])
    for row, text in enumerate(lyrics.plain.splitlines()[: height - 7], start=6):
        _center(win, row, display(text.strip()), colors["sub"])


def draw_footer(win: curses.window, offset: float, colors: dict[str, int]) -> None:
    """Key help and the current timing offset."""
    height, _width = win.getmaxyx()
    _center(win, height - 1, f"offset {offset:+.1f}s   + / - adjust   0 reset   q quit", colors["faint"])


def handle_key(key: int, view: ViewState, offsets: Offsets) -> bool:
    """Apply a key press; returns False to quit."""
    if key in (ord("q"), 27):
        return False
    delta = {ord("+"): OFFSET_STEP, ord("="): OFFSET_STEP, ord("-"): -OFFSET_STEP}.get(key)
    if delta is not None or key == ord("0"):
        view.offset = 0.0 if key == ord("0") else view.offset + (delta or 0.0)
        if view.path:
            offsets.set(view.path, view.offset)
    return True


def frame(
    win: curses.window, follower: PlayerFollower, view: ViewState, offsets: Offsets, colors: dict[str, int]
) -> None:
    """Draw one frame."""
    playback = follower.snapshot()
    if playback.path != view.path:
        view.path = playback.path
        exists = bool(playback.path) and Path(playback.path).is_file()
        view.lyrics = read(Path(playback.path)) if exists else None
        view.words = read_words(Path(playback.path)) if exists else None
        view.offset = offsets.get(playback.path)
    now = playback.now() + view.offset
    win.erase()
    draw_header(win, playback, now, colors)
    if view.words:
        draw_lines(win, view.words, int(now * 1000), colors)
    elif view.lyrics is not None:
        draw_plain(win, view.lyrics, colors)
    draw_footer(win, view.offset, colors)
    win.refresh()


def run_live(follower: PlayerFollower, state_dir: Path) -> None:
    """Start following the player and draw until the user quits."""
    follower.start()
    offsets = Offsets(state_dir)

    def loop(win: curses.window) -> None:
        curses.curs_set(0)
        win.timeout(FRAME_MS)
        colors = _init_colors()
        view = ViewState()
        while True:
            # A terminal too small for a frame raises curses.error; the next resize redraws.
            with contextlib.suppress(curses.error):
                frame(win, follower, view, offsets, colors)
            if not handle_key(win.getch(), view, offsets):
                break

    try:
        curses.wrapper(loop)
    finally:
        follower.stop()
