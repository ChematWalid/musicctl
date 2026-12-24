"""Changing what the tags of one song say, and taking that back."""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path

from ..core.config import MusicConfig
from ..core.copying import PART, link
from ..core.fsutil import atomic_write_text
from ..core.tag_writing import open_tags, write_fields
from ..errors import FileInUseError, MusicctlError, UsageError
from ..platform.files import remove, replace
from ..platform.reading import read_json_if_there

type Values = dict[str, list[str]]
"""What tags say, by the name in `FIELDS`; an empty list: there is no such tag."""

FIELDS = {"title": "title", "artist": "artist", "album": "album", "year": "date", "genre": "genre"}
"""What can be changed, and the tag that holds it."""
NEEDED = ("title", "artist")
YEAR = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")
HISTORY_FILENAME = "tag_edits.json"
KEEP_PER_SONG = 20
IN_USE = (
    "'{}' is being played, or another program has it open. Stop it or play another song, then try again. "
    "Nothing was changed."
)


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

    def last(self, file: str, said: Values) -> dict[str, Values]:
        """
        The last change of `file`, whose tags say `said`. Raises `UsageError` if there is none.

        One that was cut off before the file was replaced never happened, so it is left out.
        """
        changes = list(self.songs.get(file, []))
        while changes and not _says(said, changes[-1]["after"]) and _says(said, changes[-1]["before"]):
            changes.pop()
        if not changes:
            raise UsageError(f"The tags of '{file}' were not edited.")
        return changes[-1]

    @contextmanager
    def adding(self, file: str, before: Values, after: Values) -> Iterator[None]:
        """Write down a change of `file` that is made meanwhile. When that fails, nothing of it stays."""
        earlier = dict(self.songs)
        self.add(file, before, after)
        self.save()
        try:
            yield
        except BaseException:
            self.songs = earlier
            with suppress(OSError):
                self.save()
            raise

    def save(self) -> None:
        """Write them down."""
        atomic_write_text(self.path, json.dumps(self.songs, ensure_ascii=False))


def _says(said: Values, values: Values) -> bool:
    return all(said[name] == given for name, given in values.items())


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
    said = read_values(path)
    last = edits.last(file, said)
    if not _says(said, last["after"]):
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

    Nobody ever finds half a file, and when something fails, the file and what is remembered are as they were.
    """
    place = path.resolve()
    copy = place.with_name(f".musicctl-{uuid.uuid4().hex}{place.suffix}{PART}")
    try:
        shutil.copy2(place, copy)
        write_fields(copy, {FIELDS[name]: texts for name, texts in values.items()})
        said = read_values(copy)
        links = list(_links(cfg, place))
        with edits.adding(path.name, before, {name: said[name] for name in values}):
            replace(copy, place)
    except FileInUseError as exc:
        raise FileInUseError(IN_USE.format(path.name)) from exc
    except (OSError, MusicctlError) as exc:
        raise MusicctlError(f"Cannot write tags to {path.name}: {exc.__cause__ or exc}") from exc
    finally:
        with suppress(OSError):
            remove(copy, missing_ok=True)
    _link_again(place, links)


def _links(cfg: MusicConfig, song: Path) -> Iterator[Path]:
    """The hard links to `song` in the folders of the playlists."""
    about = song.stat()
    if about.st_nlink < 2 or not cfg.playlists_dir.is_dir():
        return
    for folder in cfg.playlists_dir.iterdir():
        if folder.is_dir():
            yield from (link for link in folder.iterdir() if os.path.samestat(link.lstat(), about))


def _link_again(song: Path, links: list[Path]) -> None:
    """Make each of `links` one to what `song` is now."""
    for old in links:
        try:
            link(song, old, again=True)
        except OSError as exc:
            raise MusicctlError(
                f"The tags are written, but {old} is still the file from before: {exc}"
            ) from exc
