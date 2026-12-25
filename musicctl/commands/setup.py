"""`musicctl setup`: the first questions, all at once in the terminal or one by one for the window."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any

from ..app import open_app
from ..core.config import MusicConfig, load_config
from ..core.downloading import take_turn
from ..core.lock import library_lock
from ..errors import EXIT_PARTIAL, CancelledError, MusicctlError, UsageError
from ..ops.library import adding, folders
from ..services import setup
from ..services.taste import change as change_taste
from ..services.taste import taste
from ..ui.plural import count
from .base import CommandSpec, Context, register
from .setup_programs import tell_or_install

HOW: dict[str, adding.How] = {"c": "copy", "m": "move", "l": "link"}
LIKED = {"genres": "Genres", "artists": "Artists"}
"""What the user can like, by its key in `[recommend]`."""
WORDS = {True: "on", False: "off", None: "not decided"}


def _option(choice: str) -> str:
    return "--" + choice.replace("_", "-")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `setup`."""
    p.add_argument("--folder", metavar="FOLDER", help="Where the music goes: made if it is not there")
    p.add_argument("--look", metavar="FOLDER", help="Only tell how many songs are in it and inside it")
    p.add_argument("--add", metavar="FOLDER", help="Add the songs in it, as `library add` does")
    p.add_argument(
        "--how", choices=tuple(HOW.values()), help="What --add does with the files (default: copy)"
    )
    p.add_argument(
        "--programs", action="store_true", help="Only tell which programs are there: name, state and text"
    )
    p.add_argument(
        "--install",
        nargs="+",
        choices=tuple(setup.PROGRAMS),
        metavar="PROGRAM",
        help=f"Install programs that are missing: {', '.join(setup.PROGRAMS)}",
    )
    for kind, what in LIKED.items():
        p.add_argument(
            f"--{kind}",
            action="extend",
            nargs="*",
            metavar="NAME",
            help=f"{what} that you like, in place of those before (no name: none)",
        )
    p.add_argument(
        "--find-artist",
        metavar="NAME",
        help="Ask YouTube Music, which is told the name, which artists it has",
    )
    for name, choice in setup.CHOICES.items():
        p.add_argument(
            _option(name), dest=name, choices=("on", "off"), help=f"{choice.question} {choice.sends}"
        )


def _answers(args: argparse.Namespace) -> bool:
    """Whether an option answers or asks something about the library, the taste or the choices."""
    given = [args.folder, args.look, args.add, args.find_artist, *(getattr(args, it) for it in setup.CHOICES)]
    return any(given) or any(getattr(args, kind) is not None for kind in LIKED)


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for options that do not fit together."""
    if args.how and not args.add:
        raise UsageError("--how goes with --add FOLDER.")
    if (args.programs or args.install) and _answers(args):
        raise UsageError("--programs and --install go with none of the other options.")


def _describe(state: dict[str, Any]) -> str:
    songs = state["library"]["songs"]
    lines = [f"Library: {songs['problem'] or songs['path']} ({count(songs['items'], 'song')})"]
    if state["needed"]:
        lines.append(f"Suggested: `musicctl setup --folder '{state['suggested']['folder']}'`")
    lines += [
        f"Songs in {it['folder']}: {it['songs']}, not in the library yet"
        for it in state["found"]
        if it["songs"]
    ]
    lines += [_program(it) for it in state["programs"]]
    lines += [f"{it['service']}: {it['state']}" for it in state["logins"]]
    lines += [
        f"{what} you like: {', '.join(state['taste'][kind]) or 'none yet'}" for kind, what in LIKED.items()
    ]
    lines += [f"{it['name']}: {it['problem'] or WORDS[it['on']]}" for it in state["choices"]]
    return "\n".join(lines)


def _program(it: dict[str, Any]) -> str:
    if it["found"]:
        update = "" if it["update"] is None else f"; to update it: {it['update'] or it['page']}"
        return f"{it['title']}: found{update}"
    return f"{it['title']}: missing, for {it['purpose']}. {', then '.join(it['steps']) or it['page']}"


def _with(ctx: Context, cfg: MusicConfig) -> Context:
    """The same command with a config that has just changed."""
    return replace(ctx, app=open_app(cfg))


def _use(ctx: Context, folder: str) -> MusicConfig:
    if ctx.dry_run:
        return folders.use(ctx.cfg, folder, create=True, dry_run=True)
    take_turn()
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
        return folders.use(ctx.cfg, folder, create=True)


def _add(ctx: Context, folder: str, how: adding.How) -> adding.Added:
    bar = ctx.steps()
    if ctx.dry_run:
        return adding.add(ctx.cfg, folder, how, True, bar)
    with library_lock(ctx.cfg.state_dir, timeout=ctx.args.lock_timeout):
        done = adding.add(ctx.cfg, folder, how, progress=bar)
    bar.finish("Songs added")
    return done


def _choose(ctx: Context, name: str, on: bool) -> Context:
    if ctx.dry_run:
        return ctx
    setup.CHOICES[name].write(ctx.cfg, on)
    return _with(ctx, load_config(ctx.cfg.path, must_exist=False))


def _like(ctx: Context, kind: str, names: list[str]) -> Context:
    return ctx if ctx.dry_run else _with(ctx, change_taste(ctx.app.context(), kind, names))


def _answer(ctx: Context) -> int:
    """Carry out what the options say, and tell how everything is then."""
    args, looked, added, before = ctx.args, None, None, ctx
    if args.folder:
        ctx = _with(ctx, _use(ctx, args.folder))
    if args.look:
        looked = setup.look_for_songs(ctx.cfg, args.look)
    if args.add:
        added = _add(ctx, args.add, args.how or "copy")
    for name in setup.CHOICES:
        if answer := getattr(args, name):
            ctx = _choose(ctx, name, answer == "on")
    for kind in LIKED:
        if (names := getattr(args, kind)) is not None:
            ctx = _like(ctx, kind, names)
    artists = setup.find_artists(args.find_artist) if args.find_artist else None
    more = {"looked": looked, "added": asdict(added) if added else None, "found_artists": artists}
    state = setup.state((before if ctx.dry_run else ctx).app.context()) | more
    lines = [_describe(state)]
    if args.folder and ctx.dry_run:
        lines.insert(0, f"Would use {args.folder} for the library.")
    if looked:
        lines.insert(0, f"{count(looked['songs'], 'song')} in {looked['folder']}")
    if artists is not None:
        lines.insert(0, f"Artists: {', '.join(artists) or 'none found'}")
    if added:
        lines.insert(0, f"{count(added.added, 'song')} added, {len(added.doubles)} in the library already")
    ctx.out.emit(state, "\n".join(lines))
    return EXIT_PARTIAL if added and added.failed else 0


def _ask(question: str, default: str = "") -> str:
    try:
        return input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default
    except EOFError as exc:
        raise CancelledError("Setup ended. What you answered is kept.") from exc


def _until[T](attempt: Callable[[], T]) -> T:
    """Ask again until the answer can be used."""
    while True:
        try:
            return attempt()
        except CancelledError:
            raise
        except MusicctlError as exc:
            print(f"  {exc}")


def _ask_folder(ctx: Context) -> Context:
    """There is never an empty library in place of one whose disk is missing."""
    songs, _ = folders.look(ctx.cfg)
    if songs.problem:
        raise MusicctlError(songs.problem)
    present = folders.is_set_up(ctx.cfg) or songs.items
    default = (
        str(ctx.cfg.tracks_dir.parent) if present else setup.state(ctx.app.context())["suggested"]["folder"]
    )

    def attempt() -> Context:
        folder = _ask("Where should your music go?", default)
        return ctx if present and folder == default else _with(ctx, _use(ctx, folder))

    return _until(attempt)


def _ask_songs(ctx: Context) -> None:
    def attempt() -> None:
        folder = _ask("Do you have songs already? Their folder (Enter: no)")
        if not folder:
            return
        looked = setup.look_for_songs(ctx.cfg, folder)
        print(f"  {count(looked['songs'], 'song')} found.")
        if looked["songs"]:
            answer = _ask("  [c]opy them, [m]ove them, or [l]eave them there and use them", "c")
            how = HOW.get(answer[:1].lower())
            if how is None:
                raise UsageError("Answer with c, m or l.")
            done = _add(ctx, folder, how)
            print(
                f"  {count(done.added, 'song')} added, {len(done.doubles)} there already, {len(done.failed)} failed."
            )

    _until(attempt)


def _ask_taste(ctx: Context) -> Context:
    now = taste(ctx.cfg)
    print("  It stays here until you allow recommendations below.")
    for kind, before in (("genres", now.genres), ("artists", now.artists)):
        said = _ask(f"Which {kind} do you like? With commas between them", ", ".join(before))
        names = [name.strip() for name in said.split(",") if name.strip()]
        if names != list(before):
            ctx = _like(ctx, kind, names)
    return ctx


def _ask_all(ctx: Context) -> int:
    """All questions, one after another."""
    ctx = _ask_folder(ctx)
    _ask_songs(ctx)
    for program in setup.programs():
        print(_program(program))
    ctx = _ask_taste(ctx)
    for it in setup.choices(ctx.cfg):
        if it["problem"]:
            print(f"{it['question']} Not possible here: {it['problem']}")
            continue
        print(it["sends"])
        on = _ask(f"{it['question']} y/n", "y" if it["on"] else "n").lower().startswith("y")
        if on != it["on"]:
            ctx = _choose(ctx, it["name"], on)
    print(
        "Your playlists: `musicctl auth spotify` or `musicctl auth ytmusic`, then `musicctl sync`. Or later."
    )
    print("Done. `musicctl setup` asks again at any time.")
    return 0


def run(ctx: Context) -> int:
    """Execute `setup`."""
    args = ctx.args
    check(args)
    if args.programs or args.install:
        return tell_or_install(ctx)
    if _answers(args) or ctx.out.json_mode or not sys.stdin.isatty():
        return _answer(ctx)
    return _ask_all(ctx)


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" when it only looks)."""
    if args.install:
        return f"Install {', '.join(args.install)}"
    if args.add:
        return f"Add the songs in {args.add}"
    if args.folder:
        return f"Change the library to {args.folder}"
    if any(getattr(args, kind) is not None for kind in LIKED):
        return "Change what you like"
    return "Change the setup" if any(getattr(args, name) for name in setup.CHOICES) else ""


COMMAND = register(
    CommandSpec(
        "setup",
        "Set musicctl up: where the music goes, your songs, missing programs, your choices",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title=title,
        check=check,
    )
)
