"""Changing what the tags of one song say, and taking that back."""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Iterator, Mapping
from contextlib import suppress
from pathlib import Path

from ..core.config import MusicConfig
from ..core.fsutil import atomic_write_text
from ..errors import MusicctlError, UsageError
from ..platform.files import remove, replace
from ..platform.reading import read_json_if_there
from .write import open_tags, write_fields

type Values = dict[str, list[str]]
"""What tags say, by the name in `FIELDS`; an empty list: there is no such tag."""

FIELDS = {"title": "title", "artist": "artist", "album": "album", "year": "date", "genre": "genre"}
"""What can be changed, and the tag that holds it."""
NEEDED = ("title", "artist")
YEAR = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")
HISTORY_FILENAME = "tag_edits.json"
KEEP_PER_SONG = 20


def read_values(path: Path) -> Values:
    """All that the tags of `path` say about `FIELDS`. Raises `MusicctlError` if it has no tags to change."""
    tags = open_tags(path, easy=True)
    return {name: [str(value) for value in tags.get(tag) or []] for name, tag in FIELDS.items()}


def checked(values: Mapping[str, list[str]]) -> Values:
    """`values` without spaces around them and without empty ones. Raises `UsageError` for what cannot be."""
    found = {name: [text for value in given if (text := value.strip())] for name, given in values.items()}
    if missing := next((name for name in NEEDED if found.get(name) == []), None):
        raise UsageError(f"A song needs a name in '{missing}'.")
    if wrong := next((year for year in found.get("year", []) if not YEAR.fullmatch(year)), None):
        raise UsageError(f"Not a year: '{wrong}'.")
    return found


class TagEdits:
    """
    `<state_dir>/tag_edits.json`: for each changed song what its tags said before and after, the last change last.

    Raises `UnreadableError` if the file is damaged.
    """

    def __init__(self, state_dir: Path) -> None:
        self.path = state_dir / HISTORY_FILENAME
        self.songs: dict[str, list[dict[str, Values]]] = read_json_if_there(self.path, {})

    def add(self, file: str, before: Values, after: Values) -> None:
        """Remember a change of `file`."""
        kept = [*self.songs.get(file, []), {"before": before, "after": after}]
        self.songs[file] = kept[-KEEP_PER_SONG:]

    def take(self, file: str) -> dict[str, Values]:
        """The last change of `file`, which is forgotten. Raises `UsageError` if there is none."""
        changes = self.songs.get(file)
        if not changes:
            raise UsageError(f"The tags of '{file}' were not edited.")
        return changes.pop()

    def save(self) -> None:
        """Write them down."""
        atomic_write_text(self.path, json.dumps(self.songs, ensure_ascii=False))


def edit(cfg: MusicConfig, file: str, values: Mapping[str, list[str]], dry_run: bool = False) -> Values:
    """
    Make the tags of the song `file` say `values`; every other tag stays, and so does the name of the file.

    Returns:
        What was different before.
    """
    wanted, path = checked(values), _song(cfg, file)
    said = read_values(path)
    before = {name: said[name] for name in wanted if said[name] != wanted[name]}
    if before and not dry_run:
        edits = TagEdits(cfg.state_dir)
        _change(cfg, path, {name: wanted[name] for name in before}, edits, before)
    return before


def undo_edit(cfg: MusicConfig, file: str, dry_run: bool = False) -> Values:
    """
    Take back the last edit of the tags of `file`; a second time does it again.

    Returns:
        What the tags say now.
    """
    path, edits = _song(cfg, file), TagEdits(cfg.state_dir)
    last, said = edits.take(file), read_values(path)
    if any(said[name] != values for name, values in last["after"].items()):
        raise MusicctlError(f"The tags of '{file}' were changed since by something else.")
    if not dry_run:
        _change(cfg, path, last["before"], edits, last["after"])
    return last["before"]


def _song(cfg: MusicConfig, file: str) -> Path:
    path = cfg.tracks_dir / file
    if Path(file).name != file or not path.is_file():
        raise UsageError(f"There is no such song: {file}")
    return path


def _change(cfg: MusicConfig, path: Path, values: Values, edits: TagEdits, before: Values) -> None:
    """
    Write `values` into a copy of `path`, remember the change, and put the copy in its place.

    Nobody ever finds half a file, and when something fails, the file is as it was.
    """
    place = path.resolve()
    copy = place.with_name(f".{place.stem}.{os.getpid()}{place.suffix}")
    try:
        shutil.copy2(place, copy)
        write_fields(copy, {FIELDS[name]: texts for name, texts in values.items()})
        said = read_values(copy)
        edits.add(path.name, before, {name: said[name] for name in values})
        links = list(_links(cfg, place))
        edits.save()
        replace(copy, place)
        for link in links:
            _link_again(place, link)
    except OSError as exc:
        raise MusicctlError(f"Cannot write tags to {path.name}: {exc}") from exc
    finally:
        with suppress(OSError):
            remove(copy, missing_ok=True)


def _links(cfg: MusicConfig, song: Path) -> Iterator[Path]:
    """The hard links to `song` in the folders of the playlists."""
    about = song.stat()
    if about.st_nlink < 2 or not cfg.playlists_dir.is_dir():
        return
    for folder in cfg.playlists_dir.iterdir():
        if folder.is_dir():
            yield from (link for link in folder.iterdir() if os.path.samestat(link.lstat(), about))


def _link_again(song: Path, link: Path) -> None:
    """Make `link` one to what `song` is now."""
    fresh = link.with_name(f".{link.name}.{os.getpid()}")
    os.link(song, fresh)
    replace(fresh, link)
