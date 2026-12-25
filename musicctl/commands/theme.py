"""`musicctl theme`: the looks of the GUI: choose one, make your own, and share them as files."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core.fsutil import atomic_write_text
from ..errors import UnusableFileError, UsageError
from ..themes import describe, editing
from ..themes.changes import Place
from ..themes.fields import Values, assigned, label
from ..themes.file import ENDING
from ..themes.readable import unreadable
from ..themes.store import BRIGHTNESS, Theme, find, keeps, themes, usable_name
from .base import CommandSpec, Context, register

TITLES = {
    "list": "",
    "check": "",
    "use": "Use the theme {}",
    "save": "Save the theme {}",
    "rename": "Rename the theme {}",
    "delete": "Delete the theme {}",
    "export": "Export the theme {}",
    "import": "Import a theme",
}
"""The actions, and what the activity log calls them."""
ALLOWED = {
    "list": {"names"},
    "check": {"set", "name"},
    "use": {"brightness", "keep_colours", "correct_colours", "usual_fonts"},
    "save": {"set", "source", "readable", "use", "was", "keep_colours", "correct_colours"},
    "rename": {"other"},
    "export": {"output"},
    "import": {"name"},
}
"""The options of each action."""


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `theme`."""
    p.add_argument("action", choices=list(TITLES), nargs="?", default="list")
    p.add_argument("theme", nargs="?", metavar="NAME", help="The theme; import: the file")
    p.add_argument("other", nargs="?", metavar="NEW", help="rename: its new name")
    p.add_argument("--names", action="store_true", help="list: only the names, one in each line")
    p.add_argument("--from", dest="source", metavar="THEME", help="save: make NAME as a copy of this theme")
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="FIELD=VALUE",
        help="save, check: with this value, such as dark.background=#000000 or corners=0",
    )
    p.add_argument("--readable", action="store_true", help="save: change colours that are hard to read")
    p.add_argument("--use", action="store_true", help="save: turn it on too")
    p.add_argument(
        "--brightness", choices=list(BRIGHTNESS), help="use: which side, for this and every other theme"
    )
    p.add_argument(
        "--keep-colours",
        action="store_true",
        help="use, save: leave its colours, also where they are hard to read",
    )
    p.add_argument(
        "--correct-colours",
        action="store_true",
        help="use, save: draw what is hard to read a little lighter or darker",
    )
    p.add_argument("--usual-fonts", action="store_true", help="use: go back to the fonts of musicctl too")
    p.add_argument("--was", default="", metavar="STAMP", help="save: only if the file is still this one")
    p.add_argument("--name", default="", help="import: the name that it gets; check: whether it is free")
    p.add_argument("-o", "--output", type=Path, help="export: file, folder, or '-' for stdout (default: .)")


def check(args: argparse.Namespace, interactive: bool = True) -> None:
    """Raises `UsageError` for a name that is missing, and for options of another action."""
    given = {name for name in set().union(*ALLOWED.values()) if getattr(args, name)}
    if wrong := sorted(given - ALLOWED.get(args.action, set())):
        options = ", ".join(
            {"source": "--from", "other": "a second name"}.get(it, f"--{it.replace('_', '-')}")
            for it in wrong
        )
        raise UsageError(f"`theme {args.action}` does not take {options}.")
    if (args.theme is None) != (args.action == "list"):
        raise UsageError(f"Use `theme {args.action}{'' if args.action == 'list' else ' NAME'}`.")
    if args.keep_colours and args.correct_colours:
        raise UsageError("Use either `--keep-colours` or `--correct-colours`.")
    if args.action == "rename" and not args.other:
        raise UsageError("Use `theme rename NAME NEW`.")


def _place(ctx: Context) -> Place:
    return Place(ctx.cfg, ctx.dry_run, ctx.args.lock_timeout)


def _values(ctx: Context) -> Values:
    return dict(map(assigned, ctx.args.set))


def _with_warning(ctx: Context, text: str, theme: Theme, keep: bool | None = None) -> str:
    keep = keeps(ctx.cfg, theme.name) if keep is None else keep
    return "\n".join(filter(None, [text, describe.told(theme, keep)]))


def _list(ctx: Context) -> None:
    if ctx.args.names:
        names = [theme.name for theme in themes(ctx.cfg)]
        ctx.out.emit(names, "\n".join(names))
        return
    found = describe.listing(ctx.cfg)
    lines = []
    for theme in found["themes"]:
        on = "*" if theme["name"] == found["look"]["theme"] else " "
        about = f"cannot be used: {theme['problem']}" if theme["problem"] else theme["about"]
        lines.append(f"{on} {theme['name']}{'' if theme['own'] else ' (of musicctl)'}  {about}".rstrip())
        if on == "*":
            lines.append(describe.told(find(ctx.cfg, theme["name"]), theme["keeps"]))
        elif theme["corrections"]:
            changed = ", ".join(sorted({it["label"].lower() for it in theme["corrections"]}))
            lines.append(f"      {'Hard to see, and kept' if theme['keeps'] else 'Corrected'}: {changed}")
    if found["look"]["problem"]:
        lines.append(found["look"]["problem"])
    lines += found["fonts"]["problems"].values()
    ctx.out.emit(found, "\n".join(filter(None, lines)))


def _check(ctx: Context) -> None:
    """What a theme would be like with other values. Nothing is written."""
    theme = editing.drafted(_place(ctx), ctx.args.theme, _values(ctx))
    data: dict[str, Any] = {"theme": describe.described(theme)}
    if ctx.args.name:
        name = usable_name(ctx.args.name)
        data |= {"name": name, "free": editing.is_free(_place(ctx), name)}
    lines = [f"  {label(key)}: {value} can be read" for key, value in data["theme"]["corrected"].items()]
    text = "\n".join([theme.name, describe.in_words(unreadable(theme.values)), *lines])
    ctx.out.emit(data, text if lines else f"All of '{theme.name}' can be read.")


def _keep(ctx: Context) -> bool | None:
    return True if ctx.args.keep_colours else False if ctx.args.correct_colours else None


def _use(ctx: Context) -> None:
    args = ctx.args
    keep = _keep(ctx)
    theme = editing.use(_place(ctx), args.theme, args.brightness or "", keep, args.usual_fonts)
    if keep is None:
        keep = keeps(ctx.cfg, theme.name)
    data = {"theme": theme.name, "corrections": [] if keep else describe.described(theme)["corrections"]}
    ctx.out.emit(data, _with_warning(ctx, f"The theme is '{theme.name}'.", theme, keep))


def _stamp(ctx: Context, name: str) -> str:
    """That of the file as it is now; empty when nothing was written."""
    return next((theme.stamp for theme in themes(ctx.cfg) if theme.name == name), "")


def _save(ctx: Context) -> None:
    args, place = ctx.args, _place(ctx)
    wish = editing.Wish(_values(ctx), args.readable, args.use, _keep(ctx))
    if args.source:
        theme = editing.copy(place, args.source, args.theme, wish)
    else:
        theme = editing.change(place, args.theme, wish, args.was)
    ctx.out.emit(
        {"theme": theme.name, "file": str(theme.path), "stamp": _stamp(ctx, theme.name)},
        _with_warning(ctx, f"Saved '{theme.name}' in {theme.path}", theme, _keep(ctx)),
    )


def _rename(ctx: Context) -> None:
    name = editing.rename(_place(ctx), ctx.args.theme, ctx.args.other)
    ctx.out.emit({"theme": name}, f"The theme is called '{name}' now.")


def _delete(ctx: Context) -> None:
    theme = editing.delete(_place(ctx), ctx.args.theme)
    ctx.out.emit(
        {"theme": theme.name}, f"Deleted the theme '{theme.name}'. `musicctl undo --theme` brings it back."
    )


def _export(ctx: Context) -> None:
    theme = find(ctx.cfg, ctx.args.theme)
    output = ctx.args.output or Path(".")
    if str(output) == "-":
        text = editing.shared(theme)
        ctx.out.emit_text({"theme": theme.name, "text": text}, text)
        return
    target = output.expanduser().resolve()
    if target.is_dir():
        target /= f"{theme.name}{ENDING}"
    if not ctx.dry_run:
        try:
            atomic_write_text(target, editing.shared(theme))
        except OSError as exc:
            raise UnusableFileError(f"Cannot write {target}: {exc}", target.parent) from exc
    ctx.out.emit({"theme": theme.name, "file": str(target)}, f"{theme.name} -> {target}")


def _import(ctx: Context) -> None:
    file = Path(ctx.args.theme).expanduser()
    theme = editing.bring(_place(ctx), file, ctx.args.name)
    left_out = list(theme.said.unknown)
    text = f"Imported the theme '{theme.name}'. `musicctl theme use \"{theme.name}\"` turns it on."
    if left_out:
        text += f"\nLeft out, as this musicctl does not know it: {', '.join(left_out)}"
    data = {"theme": theme.name, "left_out": left_out, "about": describe.described(theme)}
    ctx.out.emit(data, _with_warning(ctx, text, theme))


RUN: dict[str, Callable[[Context], None]] = {
    "list": _list,
    "check": _check,
    "use": _use,
    "save": _save,
    "rename": _rename,
    "delete": _delete,
    "export": _export,
    "import": _import,
}


def run(ctx: Context) -> int:
    """Execute `theme`."""
    check(ctx.args)
    RUN[ctx.args.action](ctx)
    return 0


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run."""
    if args.action == "export" and str(args.output) == "-":
        return ""
    return TITLES[args.action].format(args.theme)


COMMAND = register(
    CommandSpec(
        "theme",
        "Choose the look of the GUI, make your own, and share them as files",
        configure,
        run,
        mutates=False,
        without_library=("*",),
        title=title,
        check=check,
    )
)
