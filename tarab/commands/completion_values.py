"""What can be typed at an argument now, for the shell completion: `tarab completion values KIND -- WORDS`."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from itertools import chain

from ..core.activity import ActivityLog
from ..core.daily_names import WEEKDAYS
from ..core.manifest import load_manifest
from ..core.secrets import SECRETS
from ..core.snapshots import Snapshots
from ..health.base import CHECKS
from ..history.base import HISTORY
from ..language.expr import FIELDS, scripts
from ..query.base import STAGES, clauses
from ..remotes import REMOTES
from ..services.modes import MUTES
from ..services.place import SHUFFLES, SOURCE_KINDS
from ..services.player import PLAYERS
from ..services.player_settings import REPEATS
from ..services.queue import CHANGES
from ..services.stats import SECTIONS
from ..services.wrapped import CHAPTERS
from ..settings.choices import bitrates
from ..settings.table import definitions, find
from ..sinks import SINKS
from ..smart.rules import configured_rules
from ..smart.tags import TagCache, Tags
from ..sources import SOURCES
from ..themes.fields import BY_KEY
from ..themes.store import themes
from .base import Context

Words = Sequence[str]
Values = Callable[[Context, Words], Iterable[str]]
YES_NO = ("yes", "no")
_WORD = re.compile(r"""(?:[^\s"]|"[^"]*(?:"|$))+""")
"""One word of a filter or a program; a blank between quotes does not end it."""
_IN_FILES = re.compile(r"(?:^|[|;(])\s*files\s[^|;]*$")
"""The program has come to the songs of the stage `files`."""
_BARE = re.compile(r"[^\s\"'()|;\\]+")


def _of_tags(get: Callable[[str, Tags], Iterable[str]]) -> Values:
    """From the tags as they were last read: nobody waits here until a library is read."""
    return lambda ctx, words: chain.from_iterable(
        get(name, tags) for name, tags in TagCache(ctx.cfg.state_dir).entries.items()
    )


def _playlist_in(words: Words, names: Iterable[str]) -> str:
    known = {name.casefold(): name for name in names}
    return next((known[word.casefold()] for word in words[1:-1] if word.casefold() in known), "")


def _playlists(ctx: Context, words: Words) -> Iterable[str]:
    return ctx.store.names()


def _songs_of_playlist(ctx: Context, words: Words) -> Iterable[str]:
    name = _playlist_in(words, ctx.store.names())
    return [entry.filename for entry in ctx.store.load(name)] if name else []


def _pins(ctx: Context, words: Words) -> Iterable[str]:
    pins = load_manifest(ctx.cfg.state_dir)
    return [str(pin.get("file", "")) for pin in pins.get(_playlist_in(words, pins), [])]


def _versions(ctx: Context, words: Words) -> Iterable[str]:
    snapshots = Snapshots(ctx.cfg.state_dir)
    name = _playlist_in(words, snapshots.names()) or snapshots.latest_changed() or ""
    return [snapshot.stem for snapshot in snapshots.list(name)] if name else []


def _batches(ctx: Context, words: Words) -> Iterable[str]:
    entries = ActivityLog(ctx.cfg.state_dir).entries()
    return [str(gone["batch"]) for entry in entries for gone in entry.removed if gone.get("batch")]


def _keys(ctx: Context, words: Words) -> Iterable[str]:
    return SECRETS if "secret" in words[:-1] else definitions()


def _setting_values(ctx: Context, words: Words) -> Iterable[str]:
    setting = next((found for word in words[:-1] if (found := find(word))), None)
    if setting is None or "set" not in words:
        return []
    if setting.kind == "switch":
        return ("true", "false")
    return [choice.value for choice in setting.choices(ctx.cfg)] if setting.choices else []


def _player_values(ctx: Context, words: Words) -> Iterable[str]:
    of_action = {
        "shuffle": SHUFFLES,
        "repeat": REPEATS,
        "mute": (*MUTES, "toggle"),
        "queue": CHANGES,
    }
    return next((values for action, values in of_action.items() if action in words[:-1]), ())


def _origins(ctx: Context, words: Words) -> Iterable[str]:
    kind, colon, _ = words[-1].partition(":")
    if colon and (values := KINDS.get(f"{kind}s", KINDS.get(kind))):
        return [f"{kind}:{value}" for value in values(ctx, words)]
    return [kind if kind == "library" else f"{kind}:" for kind in SOURCE_KINDS]


def _chapters(ctx: Context, words: Words) -> Iterable[str]:
    before, comma, _ = words[-1].rpartition(",")
    return [f"{before}{comma}{name}" for name in CHAPTERS if name not in before.split(",")]


def _theme_fields(ctx: Context, words: Words) -> Iterable[str]:
    return [f"{key}=" for key in BY_KEY]


def _quoted(value: str) -> str:
    """As a filter takes it; "" when it cannot, as it has quotes itself."""
    if _BARE.fullmatch(value):
        return value
    return "" if '"' in value or "\\" in value else f'"{value}"'


def _begun(found: Iterable[str], typed: str) -> list[str]:
    """Those that go on from `typed`, in quotes where they need some, though `typed` may have none yet."""
    start = typed.removeprefix('"').casefold()
    fitting = (_quoted(value) for value in found if value and value.casefold().startswith(start))
    return [value for value in fitting if value]


def field_kind(name: str) -> str:
    """Which of `KINDS` the values of a filter field are ("": they cannot be listed)."""
    if FIELDS.get(name).kind == "flag":
        return "yes_no"
    kind = "songs" if name == "file" else f"{name}s"
    return kind if kind in KINDS else ""


def _terms(ctx: Context, words: Words, last: str) -> Iterable[str]:
    """Filter fields, or `field:value` once a field is typed."""
    name, colon, _ = last.partition(":")
    if colon and name in FIELDS.names():
        kind = field_kind(name)
        found = _begun(KINDS[kind](ctx, words) if kind else (), last.removeprefix(f"{name}:"))
        return [f"{name}:{value}" for value in found]
    signs = {"number": (":", ">", "<")}
    fields = [f"{name}{sign}" for name, field in FIELDS.items() for sign in signs.get(field.kind, (":",))]
    return [field for field in fields if field.startswith(last)]


def _split(text: str) -> tuple[str, str]:
    """What stays of `text`, and its last word. `text` can begin with a quote of the shell."""
    text = text[1:] if text[:1] in ("'", '"') else text
    found = [match[0] for match in _WORD.finditer(text) if match.end() == len(text)]
    last = "".join(found).lstrip("(")
    return text[: len(text) - len(last)], last


def _filter(ctx: Context, words: Words) -> Iterable[str]:
    before, last = _split(words[-1])
    return [before + term for term in _terms(ctx, words, last)]


def _program(ctx: Context, words: Words) -> Iterable[str]:
    """Stages, filters, the names of playlists, and songs for `files`, wherever the program has come to."""
    before, last = _split(words[-1])
    found = list(_terms(ctx, words, last))
    if ":" not in last:
        words_of_it = [*STAGES.names(), *clauses()]
        found += [word for word in words_of_it if word.startswith(last)] + _begun(ctx.store.names(), last)
        if _IN_FILES.search(before):
            found += _begun(KINDS["songs"](ctx, words), last)
    return [before + word for word in found]


KINDS: dict[str, Values] = {
    "albums": _of_tags(lambda name, tags: (tags.album,)),
    "artists": _of_tags(lambda name, tags: tags.artists),
    "batches": _batches,
    "download_bitrates": lambda ctx, words: ("auto", *(choice.value for choice in bitrates(ctx.cfg))),
    "chapters": _chapters,
    "checks": lambda ctx, words: CHECKS.names(),
    "filter": _filter,
    "genres": _of_tags(lambda name, tags: tags.genres),
    "history": lambda ctx, words: HISTORY.names(),
    "keys": _keys,
    "origins": _origins,
    "pins": _pins,
    "player_values": _player_values,
    "players": lambda ctx, words: PLAYERS,
    "playlists": _playlists,
    "positions": lambda ctx, words: ("start", "end"),
    "program": _program,
    "scripts": _of_tags(lambda name, tags: scripts(tags.artist + tags.title).split()),
    "scrobble_targets": lambda ctx, words: ("listenbrainz", "lastfm"),
    "sections": lambda ctx, words: (*SECTIONS, "all"),
    "seeds": _of_tags(lambda name, tags: (f"{tags.artist} - {tags.title}",) if tags.title else ()),
    "services": lambda ctx, words: REMOTES.names(),
    "setting_values": _setting_values,
    "shuffles": lambda ctx, words: SHUFFLES,
    "sinks": lambda ctx, words: SINKS.names(),
    "smart": lambda ctx, words: [rule.name for rule in configured_rules(ctx.cfg)],
    "songs": _of_tags(lambda name, tags: (name,)),
    "songs_of_playlist": _songs_of_playlist,
    "sources": lambda ctx, words: SOURCES.names(),
    "theme_fields": _theme_fields,
    "themes": lambda ctx, words: [theme.name for theme in themes(ctx.cfg)],
    "titles": _of_tags(lambda name, tags: (tags.title,)),
    "versions": _versions,
    "weekdays": lambda ctx, words: WEEKDAYS if "keep" in words[:-1] else (),
    "words": _of_tags(lambda name, tags: (*tags.artists, tags.title, tags.album)),
    "years": _of_tags(lambda name, tags: (str(tags.year),) if tags.year else ()),
    "yes_no": lambda ctx, words: YES_NO,
}
"""The name of a kind of value, and how to find what there is of it. Each gets the words of the line so far."""


def values(ctx: Context, kind: str, words: Words) -> list[str]:
    """All of `kind`, each once and sorted. One with a line break would be two for the shell, so it is left out."""
    found = KINDS[kind](ctx, words or [""])
    return sorted({value for value in found if value and value.isprintable()}, key=str.casefold)
