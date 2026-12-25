"""
Full-text search over tags and lyrics: an SQLite FTS5 index in `<state_dir>/search.db`.

The index is a cache: `update` re-reads only files whose audio or `.lrc` changed, and
deleting the database merely makes the next search rebuild it.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .core.naming import fold
from .core.progress import StepProgress, no_progress
from .lyrics.files import FileLyrics, read, sidecar
from .platform.files import remove
from .smart.tags import Tags

log = logging.getLogger("musicctl")

DB_FILENAME = "search.db"
BATCH = 200
_VERSION = 3
"""Raise it when the tables change: an index of another version is rebuilt."""
_SCHEMA = f"""
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS files;
DROP TABLE IF EXISTS vocab;
DROP TABLE IF EXISTS fts;
CREATE TABLE files(id INTEGER PRIMARY KEY, name TEXT UNIQUE, stamp TEXT, lyrics TEXT, synced INTEGER);
CREATE VIRTUAL TABLE fts USING fts5(title, artist, album, genre, lyrics, prefix='2 3');
CREATE VIRTUAL TABLE vocab USING fts5vocab(fts, 'row');
PRAGMA user_version = {_VERSION};
COMMIT;
"""

_RANK = "bm25(fts, 10, 8, 4, 2, 1), files.name"
"""Title and artist weigh more than lyrics."""


@dataclass(frozen=True)
class Found:
    """
    What a search found: `tagged` are the songs with all the words in their tags, `sung` the others.

    Both are file names, the best first.
    """

    tagged: list[str]
    sung: list[str]


def _stamps(folder: Path, names: Iterable[str]) -> dict[str, str]:
    """When each file and the lyrics beside it were changed. Looks at the folder once: asking for each is slow."""
    changed: dict[str, int] = {}
    if folder.is_dir():
        with os.scandir(folder) as entries:
            changed = {entry.name: entry.stat().st_mtime_ns for entry in entries if entry.is_file()}
    lrc = {name: sidecar(Path(name)).name for name in names}
    return {name: f"{changed.get(name, 0)}:{changed.get(lrc[name], 0)}" for name in lrc}


def _lyrics_text(lyrics: FileLyrics) -> str:
    return "\n".join(line.text for line in lyrics.lines if line.text) or lyrics.plain.strip()


_WITHOUT_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
"""Kana, and the characters of Chinese and Japanese."""


def _apart(text: str) -> str:
    """`text` with spaces where a language has none between words: there each character counts as a word."""
    return _WITHOUT_SPACES.sub(r" \g<0> ", text)


def match_expression(query: str) -> str:
    """FTS5 expression: every word must occur, `"quoted words"` as a phrase, the last word as a prefix."""
    terms = []
    for phrase, word in re.findall(r'"([^"]*)"|([^\s"]+)', fold(query)):
        tokens = re.findall(r"\w+", _apart(phrase or word))
        if tokens:
            terms.append(f'"{" ".join(tokens)}"')
    prefix = "*" if terms and not query.rstrip().endswith('"') else ""
    return " ".join(terms) + prefix


class SearchIndex:
    """Opens (creating if needed) the index of one library."""

    def __init__(self, state_dir: Path) -> None:
        """One that is locked or not accessible says nothing about its content."""
        state_dir.mkdir(parents=True, exist_ok=True)
        self.path = state_dir / DB_FILENAME
        try:
            self._prepare()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError as exc:
            log.warning("Rebuilding damaged %s: %s", self.path, exc)
            for path in (self.path, self.path.with_name(f"{DB_FILENAME}-journal")):
                remove(path, missing_ok=True)
            self._prepare()

    def _prepare(self) -> None:
        """Create missing tables. Raises `sqlite3.DatabaseError` when the file is damaged."""
        with closing(self._connect()) as db:
            if (problem := db.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
                raise sqlite3.DatabaseError(problem)
            if db.execute("PRAGMA user_version").fetchone()[0] != _VERSION:
                db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30)

    def update(self, tracks_dir: Path, tags: dict[str, Tags], progress: StepProgress = no_progress) -> None:
        """
        Bring the index in line with `tags` (filename -> tags of every library file).

        Rows that an older musicctl added have no `synced`, so those files are read again. It commits in
        batches, so that an interrupted first run is not lost. Another musicctl may be updating the index too,
        so it waits for its turn.
        """
        with closing(self._connect()) as db:
            known = dict(db.execute("SELECT name, iif(synced IS NULL, '', stamp) FROM files"))
            stamps = _stamps(tracks_dir, tags)
            stale = [n for n in known if n not in stamps]
            changed = [n for n, stamp in stamps.items() if known.get(n) != stamp]
            with db:
                db.execute("BEGIN IMMEDIATE")
                for name in stale:
                    self._forget(db, name)
            for start in range(0, len(changed), BATCH):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    for offset, name in enumerate(changed[start : start + BATCH], start=1):
                        self._forget(db, name)
                        self._add(db, tracks_dir / name, stamps[name], tags[name])
                        progress(start + offset, len(changed), f"Indexing: {name}")

    def _forget(self, db: sqlite3.Connection, name: str) -> None:
        db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM files WHERE name = ?)", (name,))
        db.execute("DELETE FROM files WHERE name = ?", (name,))

    def _add(self, db: sqlite3.Connection, path: Path, stamp: str, tags: Tags) -> None:
        artist, sep, title = path.stem.partition(" - ")
        found = read(path)
        lyrics = _lyrics_text(found)
        rowid = db.execute(
            "INSERT INTO files(name, stamp, lyrics, synced) VALUES (?, ?, ?, ?)",
            (path.name, stamp, lyrics, found.kind == "synced" and not found.machine),
        ).lastrowid
        texts = (
            tags.title or (title if sep else path.stem),
            tags.artist or artist,
            tags.album,
            " ".join(tags.genres),
            lyrics,
        )
        db.execute(
            "INSERT INTO fts(rowid, title, artist, album, genre, lyrics) VALUES (?, ?, ?, ?, ?, ?)",
            (rowid, *(_apart(fold(text)) for text in texts)),
        )

    def lyrics(self) -> dict[str, str]:
        """Filename -> lyrics text of every indexed file."""
        with closing(self._connect()) as db:
            return dict(db.execute("SELECT name, lyrics FROM files"))

    def synced(self) -> set[str]:
        """Files whose lyrics have line timing."""
        with closing(self._connect()) as db:
            return {name for (name,) in db.execute("SELECT name FROM files WHERE synced")}

    def words(self) -> dict[str, int]:
        """Every word in tags and lyrics, with the number of songs that have it."""
        with closing(self._connect()) as db:
            return dict(db.execute("SELECT term, doc FROM vocab"))

    def find(self, query: str) -> Found:
        """All songs with every word of `query` in their tags or lyrics."""
        expression = match_expression(query)
        if not expression:
            return Found([], [])
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT files.name, fts.rowid IN (SELECT rowid FROM fts WHERE fts MATCH ?) "
                f"FROM fts JOIN files ON files.id = fts.rowid WHERE fts MATCH ? ORDER BY {_RANK}",
                (f"{{title artist album genre}} : ({expression})", expression),
            ).fetchall()
        return Found([name for name, tagged in rows if tagged], [name for name, tagged in rows if not tagged])


def best_line(lyrics: str, words: list[str]) -> str:
    """The line of `lyrics` with most of the folded `words`, "" when that is not more than half of them."""

    def score(line: str) -> int:
        folded = fold(line)
        return sum(w in folded for w in words)

    best = max(lyrics.splitlines(), key=score, default="")
    return best if score(best) * 2 > len(words) else ""


def marks(line: str, words: list[str]) -> list[tuple[int, int]]:
    """Where the folded `words` are in `line`; the last one may be the beginning of a word."""
    found = ((m.span(), fold(m[0])) for m in re.finditer(r"\w+", line))
    return [span for span, word in found if word in words or (words and word.startswith(words[-1]))]
